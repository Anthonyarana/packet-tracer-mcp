"""Servidor MCP para Cisco Packet Tracer.

Ejecuta:  python -m pt_mcp.server
(normalmente lo lanza Claude Desktop según claude_desktop_config.json)
"""

from __future__ import annotations

import json
import time
from typing import Annotated, Any

try:  # mcp >= 2
    from mcp.server.mcpserver import Image, MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server, Image

from pydantic import Field

from . import escritorio as esc
from . import generadores as gen
from . import informe as inf
from . import referencias as refs

INSTRUCCIONES = """
Eres un asistente que realiza prácticas de Cisco Packet Tracer en el equipo del usuario,
deja evidencia con capturas y redacta el informe técnico.

ALCANCE: este servidor SOLO ve y controla las ventanas de Cisco Packet Tracer. Las capturas
son de la ventana de Packet Tracer o del dispositivo (nunca del escritorio) y los comandos se
envían en segundo plano, así que el usuario puede seguir usando su equipo mientras trabajas.

Flujo de la práctica:
1. iniciar_actividad(nombre) crea la carpeta de evidencias.
2. Lee las instrucciones del usuario (texto o capturas) y deduce la tabla de direccionamiento,
   VLANs, puertos y troncales. Si algo falta, pregunta. Registra la tabla con agregar_tabla.
3. capturar_pantalla() (sin ventana = ventana principal de Packet Tracer) para ver la topología.
   La primera captura de la topología guárdala con seccion="topologia".
   Para abrir un dispositivo: clic en su icono y luego en la pestaña CLI (PCs: Desktop ->
   Command Prompt o IP Configuration). Haz un clic dentro del área negra de la consola para
   que tenga el foco.
4. Genera los comandos con generar_* y aplícalos con enviar_comandos_cli(ventana="R1", ...,
   preparar=True la primera vez). Pasa una descripcion técnica e impersonal y una leyenda.
5. Verifica con verificar_dispositivo / comandos show y ping: cada captura es evidencia.
6. Al final, redacta y genera el informe (ver abajo).

Clics: clic() prueba primero en segundo plano; si Packet Tracer no reacciona lo repite en
modo "rapido" (la ventana sale al frente un instante y el foco vuelve al usuario). Si tras
enviar comandos la captura no muestra el texto, haz clic dentro de la consola y reintenta;
si sigue sin aparecer usa modo="primer_plano".

INFORME (reglas del usuario, obligatorias):
- ANTES de llamar a generar_informe pregunta SIEMPRE al usuario:
  (a) ¿El informe llevará Resumen / Abstract (con palabras clave en español e inglés) antes
      de la Introducción?
  (b) ¿Lo quieres en Word (.docx) o en código LaTeX (.tex)?
  No generes el informe sin esas respuestas. El informe NO lleva portada: empieza con el
  título y, si se pidió, el Resumen/Abstract.
- Redacción: tono técnico, objetivo e impersonal (se configuró, se verificó...), en español.
- Citas en el texto con corchetes estilo IEEE: [1], [2], numeradas en orden de aparición.
- Fuentes SOLO indexadas o certificadas: Scopus, IEEE Xplore, Web of Science, ACM, SciELO,
  Redalyc, ScienceDirect, SpringerLink, Wiley, normas ISO/IEC/IEEE/ITU/RFC, repositorios
  universitarios y documentación oficial (Cisco). Nada de blogs, wikis abiertas ni foros.
- Cada referencia necesita metadatos completos: autores, título, revista/conferencia, año,
  ISBN/ISSN, DOI y/o Scopus ID. Usa buscar_referencias y referencia_por_doi para obtenerlos
  de Crossref. NUNCA inventes un DOI, ISBN, ISSN, Scopus ID ni un enlace: si no lo encuentras,
  deja la referencia fuera o di al usuario que falta.
- Normas vigentes con su código completo (p. ej. IEEE Std 802.1Q-2022). Para terminología
  usa vocabularios normalizados (ISO/IEC/IEEE 24765), no diccionarios generales.
- generar_informe devuelve avisos de calidad (referencias sin DOI, citas sin referencia...).
  Corrígelos o coméntaselos al usuario.
"""

mcp = _Server("packet-tracer", instructions=INSTRUCCIONES)


def _texto(cmds: list[str]) -> str:
    return "\n".join(cmds)


def _con_captura(texto: str, nombre: str, ventana: str | None, descripcion: str = "",
                 seccion: str | None = None, leyenda: str | None = None):
    ruta, datos, meta = esc.capturar(nombre=nombre, ventana=ventana, descripcion=descripcion,
                                     seccion=seccion, leyenda=leyenda)
    return [f"{texto}\nCaptura guardada: {ruta}\n{json.dumps(meta, ensure_ascii=False)}",
            Image(data=datos, format="jpeg")]


# ===========================================================================
# Actividad y capturas
# ===========================================================================

@mcp.tool()
def iniciar_actividad(
    nombre: Annotated[str, Field(description="Nombre de la práctica, p. ej. 'Lab 4.2.7 Router-on-a-stick'")],
    carpeta_base: Annotated[str | None, Field(description="Carpeta donde guardar (por defecto Documentos/PacketTracer_Capturas)")] = None,
) -> str:
    """Crea la carpeta de evidencias y reinicia el registro de pasos y tablas."""
    carpeta = esc.iniciar_actividad(nombre, carpeta_base)
    return f"Actividad '{nombre}' iniciada. Las capturas se guardarán en: {carpeta}"


@mcp.tool()
def capturar_pantalla(
    nombre: Annotated[str, Field(description="Nombre descriptivo, p. ej. 'show vlan brief S1'")] = "captura",
    ventana: Annotated[str | None, Field(description="Ventana de Packet Tracer: 'R1', 'S1', 'PC0'... Vacío = ventana principal (topología)")] = None,
    descripcion: Annotated[str, Field(description="Párrafo técnico para el informe. Usa {figura} para citar el número de la figura")] = "",
    leyenda: Annotated[str | None, Field(description="Leyenda clara y concisa: 'Topología de la red implementada'")] = None,
    seccion: Annotated[str, Field(description="topologia | desarrollo | verificacion | resultados")] = "desarrollo",
    registrar: Annotated[bool, Field(description="Incluir en el informe (False para capturas solo de navegación)")] = True,
):
    """Captura una ventana de Packet Tracer (aunque esté detrás de otras) y la devuelve.
    Solo puede capturar ventanas de Packet Tracer, nunca el resto del escritorio."""
    ruta, datos, meta = esc.capturar(nombre=nombre, ventana=ventana, descripcion=descripcion,
                                     registrar=registrar, seccion=seccion, leyenda=leyenda)
    texto = f"Captura guardada: {ruta}" if ruta else "Captura de navegación (no va al informe)."
    return [f"{texto}\n{json.dumps(meta, ensure_ascii=False)}", Image(data=datos, format="jpeg")]


@mcp.tool()
def listar_ventanas() -> str:
    """Lista las ventanas abiertas de Packet Tracer (principal y dispositivos: R1, S1, PC0...)."""
    v = esc.listar_ventanas()
    return json.dumps(v, ensure_ascii=False, indent=1) if v else "No hay ventanas de Packet Tracer abiertas."


@mcp.tool()
def seleccionar_ventana(
    titulo: Annotated[str | None, Field(description="'R1', 'S1', 'PC0'... Vacío = ventana principal")] = None,
) -> str:
    """Elige la ventana de Packet Tracer con la que trabajar, SIN traerla al frente."""
    return json.dumps(esc.seleccionar_ventana(titulo), ensure_ascii=False)


# ===========================================================================
# Mouse y teclado (siempre sobre Packet Tracer)
# ===========================================================================

@mcp.tool()
def clic(
    x: Annotated[float, Field(description="X en la última captura devuelta")],
    y: Annotated[float, Field(description="Y en la última captura devuelta")],
    boton: Annotated[str, Field(description="left | right | middle")] = "left",
    veces: Annotated[int, Field(description="1 = clic, 2 = doble clic")] = 1,
    modo: Annotated[str, Field(description="auto (segundo plano y, si no reacciona, rápido) | segundo_plano | rapido")] = "auto",
    capturar_despues: Annotated[bool, Field(description="Devolver una captura tras el clic")] = True,
):
    """Clic en un punto de la última captura (un dispositivo, la pestaña CLI, un botón)."""
    usado = esc.clic(x, y, boton, veces, modo)
    texto = f"Clic hecho (modo {usado})."
    if not capturar_despues:
        return texto
    time.sleep(0.4)
    _, datos, meta = esc.capturar(nombre="navegacion", registrar=False, retardo=0)
    return [f"{texto}\n{json.dumps(meta, ensure_ascii=False)}", Image(data=datos, format="jpeg")]


@mcp.tool()
def arrastrar(
    x1: float, y1: float, x2: float, y2: float,
    capturar_despues: bool = True,
):
    """Arrastra de (x1,y1) a (x2,y2) en coordenadas de la última captura (p. ej. colocar un
    dispositivo). Usa el modo rápido: Packet Tracer sale al frente un instante."""
    esc.arrastrar(x1, y1, x2, y2)
    if not capturar_despues:
        return "Arrastre hecho."
    _, datos, meta = esc.capturar(nombre="navegacion", registrar=False, retardo=0)
    return [f"Arrastre hecho.\n{json.dumps(meta, ensure_ascii=False)}", Image(data=datos, format="jpeg")]


@mcp.tool()
def desplazar(
    cantidad: Annotated[int, Field(description="Positivo = arriba, negativo = abajo")],
    x: float | None = None, y: float | None = None,
) -> str:
    """Scroll en la ventana de la última captura (opcionalmente sobre un punto)."""
    esc.desplazar(cantidad, x, y)
    return "Scroll hecho."


@mcp.tool()
def presionar_teclas(
    teclas: Annotated[str, Field(description="Ej.: 'enter', 'ctrl+z', 'tab tab enter', 'ctrl+shift+6'")],
    ventana: Annotated[str | None, Field(description="Ventana de Packet Tracer; vacío = la última usada")] = None,
) -> str:
    """Pulsa teclas en la ventana de Packet Tracer, en segundo plano."""
    esc.teclas(teclas, ventana)
    return f"Teclas enviadas: {teclas}"


@mcp.tool()
def escribir_texto(
    texto: Annotated[str, Field(description="Texto para el campo con foco (IP, máscara, nombre...)")],
    enter: bool = False,
    ventana: Annotated[str | None, Field(description="Ventana de Packet Tracer; vacío = la última usada")] = None,
) -> str:
    """Escribe texto en el campo con foco de la ventana de Packet Tracer, en segundo plano."""
    esc.escribir_texto(texto, enter, ventana)
    return "Texto escrito."


@mcp.tool()
def esperar(segundos: Annotated[float, Field(ge=0, le=120)] = 2) -> str:
    """Espera (p. ej. a que converja STP/OSPF o a que el DHCP asigne IP)."""
    time.sleep(segundos)
    return f"Esperé {segundos} s."


# ===========================================================================
# CLI
# ===========================================================================

@mcp.tool()
def enviar_comandos_cli(
    comandos: Annotated[list[str] | str, Field(description="Lista de comandos o texto con un comando por línea")],
    ventana: Annotated[str | None, Field(description="Ventana del dispositivo (R1, S1...). Vacío = la última usada")] = None,
    preparar: Annotated[bool, Field(description="Antes: Enter, responder 'no' al diálogo inicial, enable y terminal length 0")] = False,
    modo: Annotated[str, Field(description="segundo_plano (no interrumpe al usuario) | primer_plano (plan B)")] = "segundo_plano",
    retardo: Annotated[float, Field(description="Segundos entre líneas")] = 0.35,
    capturar_al_final: bool = True,
    nombre_captura: str = "configuracion",
    descripcion: Annotated[str, Field(description="Párrafo técnico e impersonal para el informe; admite {figura} y {tabla}")] = "",
    leyenda: Annotated[str | None, Field(description="Leyenda de la figura, p. ej. 'Configuración de subinterfaces en R1'")] = None,
):
    """Escribe comandos en la CLI de un dispositivo de Packet Tracer y captura el resultado.
    La pestaña CLI del dispositivo debe estar abierta y con el foco en la consola."""
    if isinstance(comandos, str):
        comandos = comandos.splitlines()
    lineas = (gen.preparar_cli() if preparar else []) + comandos
    n = esc.enviar_comandos(lineas, ventana=ventana, modo=modo, retardo=retardo)
    texto = f"Enviados {n} comandos{' a ' + ventana if ventana else ''}."
    if not capturar_al_final:
        return texto
    return _con_captura(texto, nombre_captura, ventana, descripcion, "desarrollo", leyenda)


@mcp.tool()
def verificar_dispositivo(
    ventana: Annotated[str, Field(description="Ventana del dispositivo (R1, S1...)")],
    tipo: Annotated[str, Field(description="switch | router | switch_capa3 | dhcp | ospf | vtp")] = "switch",
    comandos_extra: list[str] | None = None,
    captura_por_comando: Annotated[bool, Field(description="Una captura por cada show (mejor evidencia)")] = True,
):
    """Ejecuta los show de verificación habituales y captura la salida como evidencia."""
    cmds = gen.comandos_verificacion(tipo) + (comandos_extra or [])
    esc.teclas("ctrl+z", ventana)  # sale del modo configuración sin dar error en EXEC
    esc.enviar_comandos(["", "enable", "terminal length 0"], ventana=ventana, retardo=0.3,
                        registrar=False)
    salida: list[Any] = []
    if captura_por_comando:
        for c in cmds:
            esc.enviar_comandos(["", c], ventana=ventana, retardo=0.8)
            salida += _con_captura(f"{ventana}: {c}", f"{c} {ventana}", ventana,
                                   seccion="verificacion")
    else:
        esc.enviar_comandos(cmds, ventana=ventana, retardo=0.8)
        salida += _con_captura(f"{ventana}: {', '.join(cmds)}", f"verificacion {ventana}", ventana,
                               seccion="verificacion")
    return salida


# ===========================================================================
# Generadores de configuración (devuelven comandos; aplícalos con enviar_comandos_cli)
# ===========================================================================

@mcp.tool()
def generar_config_switch_vlans(
    vlans: Annotated[list[dict], Field(description='[{"id":10,"nombre":"VENTAS"}, ...]')],
    puertos_acceso: Annotated[list[dict] | None, Field(description='[{"interfaces":"fa0/1-10","vlan":10,"portfast":true,"voz":150}]')] = None,
    puertos_troncales: Annotated[list[dict] | None, Field(description='[{"interfaces":"gi0/1","permitidas":[10,20,99],"nativa":99}]')] = None,
    hostname: str | None = None,
    vlan_gestion: Annotated[dict | None, Field(description='{"id":99,"ip":"192.168.99.11/24"}')] = None,
    gateway_gestion: str | None = None,
    apagar_no_usados: Annotated[str | None, Field(description="Rango a apagar, p. ej. 'fa0/20-24'")] = None,
    encapsulacion_dot1q: Annotated[bool, Field(description="True para 3560/3650")] = False,
    vtp: Annotated[dict | None, Field(description='{"modo":"server","dominio":"CCNA","password":"cisco"}')] = None,
    guardar: bool = True,
) -> str:
    """Genera la configuración de un switch capa 2: VLANs, puertos de acceso, troncales, VLAN de gestión."""
    return _texto(gen.config_switch_vlans(vlans, puertos_acceso, puertos_troncales, hostname,
                                          vlan_gestion, gateway_gestion, apagar_no_usados,
                                          encapsulacion_dot1q, vtp, guardar))


@mcp.tool()
def generar_router_on_a_stick(
    interfaz_fisica: Annotated[str, Field(description="Interfaz hacia el switch, p. ej. 'g0/0'")],
    subinterfaces: Annotated[list[dict], Field(description='[{"vlan":10,"ip":"192.168.10.1/24"},{"vlan":99,"ip":"192.168.99.1/24","nativa":true},{"vlan":20,"ip":"192.168.20.1/24","helper":"192.168.1.10"}]')],
    hostname: str | None = None,
    guardar: bool = True,
) -> str:
    """Genera el enrutamiento inter-VLAN con subinterfaces 802.1Q (router-on-a-stick)."""
    return _texto(gen.config_router_on_a_stick(interfaz_fisica, subinterfaces, hostname, guardar))


@mcp.tool()
def generar_switch_capa3(
    svis: Annotated[list[dict], Field(description='[{"vlan":10,"ip":"192.168.10.1/24","nombre":"VENTAS"}]')],
    hostname: str | None = None,
    vlans: list[dict] | None = None,
    puertos_ruteados: Annotated[list[dict] | None, Field(description='[{"interfaz":"g0/1","ip":"10.0.0.1/30"}]')] = None,
    puertos_acceso: list[dict] | None = None,
    puertos_troncales: list[dict] | None = None,
    guardar: bool = True,
) -> str:
    """Genera enrutamiento inter-VLAN en switch multicapa (ip routing + interfaces VLAN/SVI)."""
    return _texto(gen.config_switch_capa3(svis, hostname, vlans, puertos_ruteados,
                                          puertos_acceso, puertos_troncales, guardar))


@mcp.tool()
def generar_interfaces_router(
    interfaces: Annotated[list[dict], Field(description='[{"interfaz":"s0/0/0","ip":"10.0.0.1/30","clock_rate":64000}]')],
    hostname: str | None = None,
    guardar: bool = True,
) -> str:
    """Genera direccionamiento de interfaces físicas de un router."""
    return _texto(gen.config_interfaces_router(interfaces, hostname, guardar))


@mcp.tool()
def generar_dhcp(
    pools: Annotated[list[dict], Field(description='[{"nombre":"VLAN10","red":"192.168.10.0/24","gateway":"192.168.10.1","dns":"8.8.8.8","excluir":["192.168.10.1","192.168.10.10"]}]')],
    hostname: str | None = None,
    guardar: bool = True,
) -> str:
    """Genera pools DHCP en un router o switch capa 3."""
    return _texto(gen.config_dhcp(pools, hostname, guardar))


@mcp.tool()
def generar_enrutamiento(
    tipo: Annotated[str, Field(description="estatica | ospf | rip | eigrp")],
    hostname: str | None = None,
    rutas_estaticas: Annotated[list[dict] | None, Field(description='[{"red":"192.168.20.0/24","siguiente_salto":"10.0.0.2"}]')] = None,
    redes: Annotated[list[str] | None, Field(description='Redes a anunciar: ["192.168.10.0/24","10.0.0.0/30"]')] = None,
    proceso: int = 1,
    area: int = 0,
    router_id: str | None = None,
    pasivas: list[str] | None = None,
    ruta_por_defecto: str | None = None,
    propagar_defecto: bool = False,
    guardar: bool = True,
) -> str:
    """Genera rutas estáticas, ruta por defecto, OSPF, RIPv2 o EIGRP."""
    return _texto(gen.config_enrutamiento(tipo, hostname, rutas_estaticas, redes, proceso, area,
                                          router_id, pasivas, ruta_por_defecto,
                                          propagar_defecto, guardar))


@mcp.tool()
def generar_config_basica(
    hostname: str,
    enable_secret: str | None = None,
    password_consola: str | None = None,
    password_vty: str | None = None,
    banner: str | None = None,
    cifrar_passwords: bool = True,
    ssh: Annotated[dict | None, Field(description='{"dominio":"cisco.com","usuario":"admin","password":"cisco","bits":1024}')] = None,
    guardar: bool = True,
) -> str:
    """Genera la configuración básica: hostname, contraseñas, banner, SSH."""
    return _texto(gen.config_basica(hostname, enable_secret, password_consola, password_vty,
                                    banner, cifrar_passwords, ssh, guardar=guardar))


@mcp.tool()
def generar_comandos_pc(
    ip: Annotated[str | None, Field(description="'192.168.10.10/24' (vacío si es por DHCP)")] = None,
    gateway: str | None = None,
    dhcp: bool = False,
    ping_a: list[str] | None = None,
) -> str:
    """Comandos para el Command Prompt de una PC de Packet Tracer (ipconfig y pings)."""
    return _texto(gen.comandos_pc(ip, gateway, dhcp, ping_a))


@mcp.tool()
def comandos_verificacion(
    tipo: Annotated[str, Field(description="switch | router | switch_capa3 | dhcp | ospf | vtp")],
) -> str:
    """Devuelve los comandos show recomendados para verificar un tipo de configuración."""
    return _texto(gen.comandos_verificacion(tipo))


# ===========================================================================
# Informe
# ===========================================================================

@mcp.tool()
def registrar_paso(
    titulo: str,
    descripcion: Annotated[str, Field(description="Párrafo técnico e impersonal")] = "",
    comandos: list[str] | None = None,
    dispositivo: str | None = None,
    seccion: Annotated[str, Field(description="topologia | desarrollo | verificacion | resultados")] = "desarrollo",
) -> str:
    """Añade al informe un paso sin captura (una explicación o un bloque de comandos)."""
    esc.ESTADO.pasos.append(esc.Paso(titulo=titulo, descripcion=descripcion, comandos=comandos or [],
                                     dispositivo=dispositivo,
                                     seccion=esc.normalizar_seccion(seccion)))
    return f"Paso '{titulo}' registrado ({len(esc.ESTADO.pasos)} en total)."


@mcp.tool()
def agregar_tabla(
    titulo: Annotated[str, Field(description="Descripción de la tabla: 'Tabla de direccionamiento IPv4'")],
    encabezados: Annotated[list[str], Field(description='["Dispositivo","Interfaz","Dirección IP","Máscara","Gateway"]')],
    filas: Annotated[list[list[str]], Field(description='[["R1","G0/0.10","192.168.10.1","255.255.255.0","N/A"], ...]')],
    seccion: Annotated[str, Field(description="topologia | desarrollo | verificacion | resultados")] = "topologia",
) -> str:
    """Añade una tabla al informe (título encima: 'Tabla X: ...'). Ideal para la tabla de
    direccionamiento, la de VLANs o un resumen de pruebas de conectividad."""
    esc.ESTADO.tablas.append(inf.Tabla(titulo, encabezados, filas, esc.normalizar_seccion(seccion)))
    return f"Tabla '{titulo}' agregada ({len(esc.ESTADO.tablas)} en total)."


@mcp.tool()
def buscar_referencias(
    consulta: Annotated[str, Field(description="Términos o ecuación de búsqueda, p. ej. 'inter-VLAN routing 802.1Q campus network'")],
    filas: Annotated[int, Field(ge=1, le=20)] = 5,
    desde_anio: Annotated[int | None, Field(description="Solo trabajos publicados desde este año")] = None,
    tipo: Annotated[str | None, Field(description="articulo | conferencia | libro | capitulo | norma")] = None,
) -> str:
    """Busca trabajos con DOI en Crossref y devuelve sus metadatos reales (autores, título,
    revista, año, ISSN/ISBN, DOI), listos para pasarlos a generar_informe."""
    try:
        res = refs.buscar_crossref(consulta, filas, desde_anio, tipo)
    except Exception as e:
        return f"No se pudo consultar Crossref ({e}). Comprueba la conexión a Internet."
    return json.dumps(res, ensure_ascii=False, indent=1) if res else "Sin resultados."


@mcp.tool()
def referencia_por_doi(
    doi: Annotated[str, Field(description="DOI, p. ej. '10.1109/ACCESS.2021.3051234'")],
) -> str:
    """Comprueba un DOI en Crossref y devuelve sus metadatos completos (con Scopus ID si el
    usuario configuró SCOPUS_API_KEY). Úsalo para validar cada referencia antes del informe."""
    try:
        return json.dumps(refs.por_doi(doi), ensure_ascii=False, indent=1)
    except Exception as e:
        return f"No se pudo verificar el DOI {doi}: {e}. No lo uses sin comprobarlo."


@mcp.tool()
def generar_informe(
    formato: Annotated[str, Field(description="docx | tex  (pregúntaselo al usuario antes)")],
    incluir_resumen: Annotated[bool, Field(description="True si el usuario quiere Resumen/Abstract (pregúntaselo antes)")],
    titulo: Annotated[str, Field(description="Título del informe")],
    introduccion: Annotated[str, Field(description="Introducción con citas [n]; párrafos separados por línea en blanco")],
    conclusiones: Annotated[list[str] | str, Field(description="Conclusiones, una por elemento")],
    referencias: Annotated[list[dict] | None, Field(description=(
        'Referencias en orden de cita [1], [2]... Cada una: {"tipo":"articulo|conferencia|libro|capitulo|norma|tesis|web",'
        '"autores":["Apellido, Nombre"],"titulo":"...","revista":"...","conferencia":"...","volumen":"","numero":"",'
        '"paginas":"","anio":2023,"editorial":"","ciudad":"","codigo":"ISO/IEC 25010:2023","organizacion":"",'
        '"issn":"","isbn":"","doi":"","scopus_id":"","handle":"","url":""}'))] = None,
    resumen: Annotated[str | None, Field(description="Resumen en español (si incluir_resumen)")] = None,
    palabras_clave: list[str] | None = None,
    abstract: Annotated[str | None, Field(description="Abstract en inglés (si incluir_resumen)")] = None,
    keywords: list[str] | None = None,
    objetivo_general: str | None = None,
    objetivos_especificos: list[str] | None = None,
    marco_teorico: Annotated[list[dict] | str | None, Field(description='Texto o [{"subtitulo":"VLAN","texto":"... [1]"}]')] = None,
    analisis: Annotated[str | None, Field(description="Análisis de resultados")] = None,
    recomendaciones: list[str] | str | None = None,
    interlineado: Annotated[float, Field(description="1.15 o 1.5")] = 1.15,
    numeracion: Annotated[str, Field(description="derecha | centro")] = "derecha",
    incluir_comandos: bool = True,
) -> str:
    """Genera el informe técnico (sin portada): título, Resumen/Abstract opcional,
    Introducción, Objetivos, Marco teórico, Topología, Desarrollo, Verificación, Análisis,
    Conclusiones, Recomendaciones y Referencias IEEE, con todas las capturas y tablas.
    Times New Roman, títulos 16 pt en mayúsculas, cuerpo 12 pt justificado, figuras con
    'Figura X:' debajo y tablas con 'Tabla X:' encima."""
    d = inf.DatosInforme(
        titulo=titulo, formato=formato, incluir_resumen=incluir_resumen,
        resumen=resumen if incluir_resumen else None,
        palabras_clave=(palabras_clave or []) if incluir_resumen else [],
        abstract=abstract if incluir_resumen else None,
        keywords=(keywords or []) if incluir_resumen else [],
        introduccion=introduccion, objetivo_general=objetivo_general,
        objetivos_especificos=objetivos_especificos or [], marco_teorico=marco_teorico,
        analisis=analisis, conclusiones=conclusiones, recomendaciones=recomendaciones,
        referencias=referencias or [], interlineado=interlineado, numeracion=numeracion,
        incluir_comandos=incluir_comandos,
    )
    ruta, avisos = inf.generar(d, esc.ESTADO.pasos, esc.ESTADO.tablas, esc.ESTADO.carpeta)
    texto = (f"Informe generado: {ruta} ({len(esc.ESTADO.pasos)} pasos, "
             f"{len(esc.ESTADO.tablas)} tablas, {len(d.referencias)} referencias).")
    pdf = ruta.with_suffix(".pdf")
    if ruta.suffix == ".tex" and pdf.exists():
        texto += f"\nPDF compilado: {pdf}"
    if avisos:
        texto += "\n\nAvisos de calidad:\n- " + "\n- ".join(avisos)
    return texto


# ===========================================================================
# Prompts
# ===========================================================================

@mcp.prompt()
def realizar_actividad(instrucciones: str) -> str:
    """Plantilla para pedir que se realice una práctica completa de Packet Tracer."""
    return (
        "Realiza esta actividad de Cisco Packet Tracer en mi equipo usando las herramientas del "
        "servidor packet-tracer. Empieza con iniciar_actividad, registra la tabla de "
        "direccionamiento con agregar_tabla, captura la topología (seccion='topologia'), "
        "configura cada dispositivo, verifica con show y ping, y captura cada evidencia con una "
        "leyenda clara. Al terminar, pregúntame si el informe lleva Resumen/Abstract y si lo "
        "quiero en Word o LaTeX antes de generarlo.\n\nInstrucciones de la actividad:\n"
        f"{instrucciones}"
    )


@mcp.prompt()
def redactar_informe(tema: str) -> str:
    """Plantilla para redactar solo el informe de la actividad ya realizada."""
    return (
        "Redacta el informe técnico de la actividad realizada con el servidor packet-tracer, "
        "sin portada. Antes de generarlo pregúntame: (1) si lleva Resumen/Abstract con "
        "palabras clave en español e inglés y (2) si lo quiero en Word (.docx) o LaTeX (.tex). "
        "Busca fuentes indexadas con buscar_referencias, valida cada DOI con referencia_por_doi "
        "y cita en estilo IEEE [1], [2]. Tono técnico, objetivo e impersonal.\n\n"
        f"Tema / práctica: {tema}"
    )


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
