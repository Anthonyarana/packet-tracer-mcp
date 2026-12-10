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

INSTRUCCIONES = """
Eres un asistente que realiza prácticas de Cisco Packet Tracer en el equipo del usuario
y deja evidencia con capturas. Flujo recomendado:

1. iniciar_actividad(nombre) para crear la carpeta de evidencias.
2. Lee las instrucciones del usuario (texto o capturas que te envíe) y deduce la tabla de
   direccionamiento, VLANs, puertos y enlaces troncales. Si algo falta, pregunta.
3. capturar_pantalla() para ver Packet Tracer. Para abrir un dispositivo haz clic en su
   icono de la topología (clic con las coordenadas de la captura) y luego en la pestaña CLI.
   Para PCs: pestaña Desktop -> Command Prompt o IP Configuration.
4. Genera los comandos con las herramientas generar_* (o escríbelos tú) y aplícalos con
   enviar_comandos_cli(ventana="<nombre del dispositivo>", preparar=True la primera vez).
5. Verifica con comandos show (comandos_verificacion) y captura cada resultado
   con un nombre descriptivo: estas capturas son la evidencia.
6. Prueba conectividad con ping desde las PCs y captura.
7. Al final, generar_informe() crea un .docx con todas las capturas y comandos.

Notas: las coordenadas de clic/arrastrar se toman de la ÚLTIMA captura. La ventana de cada
dispositivo en Packet Tracer se titula con su nombre (R1, S1, PC0...). Si el pegado falla,
usa modo='teclear'. Mover el mouse a una esquina de la pantalla aborta la automatización.
"""

mcp = _Server("packet-tracer", instructions=INSTRUCCIONES)


def _texto(cmds: list[str]) -> str:
    return "\n".join(cmds)


def _con_captura(texto: str, nombre: str, ventana: str | None, descripcion: str = ""):
    ruta, datos, meta = esc.capturar(nombre=nombre, ventana=ventana, descripcion=descripcion)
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
    """Crea la carpeta de evidencias y reinicia el registro de pasos."""
    carpeta = esc.iniciar_actividad(nombre, carpeta_base)
    return f"Actividad '{nombre}' iniciada. Las capturas se guardarán en: {carpeta}"


@mcp.tool()
def capturar_pantalla(
    nombre: Annotated[str, Field(description="Nombre descriptivo, p. ej. 'show vlan brief S1'")] = "captura",
    ventana: Annotated[str | None, Field(description="Título (o parte) de la ventana a capturar; vacío = pantalla completa")] = None,
    descripcion: Annotated[str, Field(description="Texto que irá en el informe bajo esta captura")] = "",
    registrar: Annotated[bool, Field(description="Incluir en el informe (False para capturas solo de navegación)")] = True,
):
    """Toma una captura (pantalla completa o una ventana), la guarda como evidencia y la devuelve."""
    ruta, datos, meta = esc.capturar(nombre=nombre, ventana=ventana,
                                     descripcion=descripcion, registrar=registrar)
    return [f"Captura guardada: {ruta}\n{json.dumps(meta, ensure_ascii=False)}",
            Image(data=datos, format="jpeg")]


@mcp.tool()
def listar_ventanas() -> str:
    """Lista las ventanas abiertas (útil para saber qué dispositivos de Packet Tracer están abiertos)."""
    v = esc.listar_ventanas()
    return json.dumps(v, ensure_ascii=False, indent=1) if v else "No se pudieron listar ventanas (¿no es Windows?)."


@mcp.tool()
def enfocar_ventana(
    titulo: Annotated[str, Field(description="Título o parte: 'Cisco Packet Tracer', 'R1', 'S1', 'PC0'...")],
    maximizar: bool = False,
) -> str:
    """Trae al frente una ventana (la principal de Packet Tracer o la de un dispositivo)."""
    return json.dumps(esc.enfocar_ventana(titulo, maximizar), ensure_ascii=False)


# ===========================================================================
# Mouse y teclado
# ===========================================================================

@mcp.tool()
def clic(
    x: Annotated[float, Field(description="X en la última captura devuelta")],
    y: Annotated[float, Field(description="Y en la última captura devuelta")],
    boton: Annotated[str, Field(description="left | right | middle")] = "left",
    veces: Annotated[int, Field(description="1 = clic, 2 = doble clic")] = 1,
    capturar_despues: Annotated[bool, Field(description="Devolver una captura tras el clic")] = True,
):
    """Hace clic en un punto de la última captura (p. ej. un dispositivo, la pestaña CLI, un botón)."""
    rx, ry = esc.clic(x, y, boton, veces)
    if not capturar_despues:
        return f"Clic en pantalla ({rx}, {ry})."
    ruta, datos, meta = esc.capturar(nombre="navegacion", registrar=False)
    return [f"Clic en pantalla ({rx}, {ry}).\n{json.dumps(meta)}", Image(data=datos, format="jpeg")]


@mcp.tool()
def arrastrar(
    x1: float, y1: float, x2: float, y2: float,
    capturar_despues: bool = True,
):
    """Arrastra con el mouse de (x1,y1) a (x2,y2) en coordenadas de la última captura
    (p. ej. para colocar un dispositivo en el área de trabajo)."""
    esc.arrastrar(x1, y1, x2, y2)
    if not capturar_despues:
        return "Arrastre hecho."
    ruta, datos, meta = esc.capturar(nombre="navegacion", registrar=False)
    return [f"Arrastre hecho.\n{json.dumps(meta)}", Image(data=datos, format="jpeg")]


@mcp.tool()
def desplazar(
    cantidad: Annotated[int, Field(description="Positivo = arriba, negativo = abajo")],
    x: float | None = None, y: float | None = None,
) -> str:
    """Hace scroll (opcionalmente sobre un punto de la última captura)."""
    esc.desplazar(cantidad, x, y)
    return "Scroll hecho."


@mcp.tool()
def presionar_teclas(
    teclas: Annotated[str, Field(description="Ej.: 'enter', 'ctrl+c', 'tab tab enter', 'ctrl+shift+6'")],
) -> str:
    """Pulsa teclas o combinaciones (separadas por espacios se pulsan en secuencia)."""
    esc.teclas(teclas)
    return f"Teclas enviadas: {teclas}"


@mcp.tool()
def escribir_texto(
    texto: Annotated[str, Field(description="Texto a escribir en el campo con foco (IP, máscara, nombre...)")],
    enter: bool = False,
) -> str:
    """Escribe texto en el campo que tenga el foco (se pega vía portapapeles)."""
    esc.escribir_texto(texto, enter)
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
    ventana: Annotated[str | None, Field(description="Ventana del dispositivo (R1, S1...). Vacío = la que tenga el foco")] = None,
    preparar: Annotated[bool, Field(description="Antes: Enter, responder 'no' al diálogo inicial, enable y terminal length 0")] = False,
    modo: Annotated[str, Field(description="linea | bloque | teclear")] = "linea",
    retardo: Annotated[float, Field(description="Segundos entre líneas")] = 0.35,
    capturar_al_final: bool = True,
    nombre_captura: str = "configuracion",
    descripcion: str = "",
):
    """Escribe comandos en la CLI de un dispositivo de Packet Tracer y captura el resultado.
    Antes de usarla la pestaña CLI del dispositivo debe estar abierta (y con el cursor en ella:
    si hace falta, haz clic dentro del área negra de la consola)."""
    if isinstance(comandos, str):
        comandos = comandos.splitlines()
    if ventana:
        esc.enfocar_ventana(ventana)
    lineas = (gen.preparar_cli() if preparar else []) + comandos
    n = esc.enviar_comandos(lineas, modo=modo, retardo=retardo)
    texto = f"Enviados {n} comandos{' a ' + ventana if ventana else ''}."
    if not capturar_al_final:
        return texto
    return _con_captura(texto, nombre_captura, ventana, descripcion)


@mcp.tool()
def verificar_dispositivo(
    ventana: Annotated[str, Field(description="Ventana del dispositivo (R1, S1...)")],
    tipo: Annotated[str, Field(description="switch | router | switch_capa3 | dhcp | ospf | vtp")] = "switch",
    comandos_extra: list[str] | None = None,
    captura_por_comando: Annotated[bool, Field(description="Una captura por cada show (mejor evidencia)")] = True,
):
    """Ejecuta los show de verificación habituales y captura la salida como evidencia."""
    cmds = gen.comandos_verificacion(tipo) + (comandos_extra or [])
    esc.enfocar_ventana(ventana)
    esc.teclas("ctrl+z")  # sale del modo configuración sin dar error en EXEC
    esc.enviar_comandos(["", "enable", "terminal length 0"], retardo=0.3)
    esc.ESTADO.ultimos_comandos = []
    salida: list[Any] = []
    if captura_por_comando:
        for c in cmds:
            esc.enviar_comandos(["", c], retardo=0.8)
            salida += _con_captura(f"{ventana}: {c}", f"{c} {ventana}", ventana)
    else:
        esc.enviar_comandos(cmds, retardo=0.8)
        salida += _con_captura(f"{ventana}: {', '.join(cmds)}", f"verificacion {ventana}", ventana)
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
    descripcion: str = "",
    comandos: list[str] | None = None,
) -> str:
    """Añade al informe un paso sin captura (p. ej. una tabla de direccionamiento o una explicación)."""
    esc.ESTADO.pasos.append(esc.Paso(titulo=titulo, descripcion=descripcion, comandos=comandos or []))
    return f"Paso '{titulo}' registrado ({len(esc.ESTADO.pasos)} en total)."


@mcp.tool()
def generar_informe(
    titulo: str | None = None,
    autor: str | None = None,
    incluir_comandos: bool = True,
) -> str:
    """Crea un informe .docx con todos los pasos, comandos y capturas de la actividad."""
    ruta = esc.generar_informe(titulo, autor, incluir_comandos)
    return f"Informe generado: {ruta} ({len(esc.ESTADO.pasos)} pasos)."


# ===========================================================================
# Prompt
# ===========================================================================

@mcp.prompt()
def realizar_actividad(instrucciones: str) -> str:
    """Plantilla para pedir que se realice una práctica completa de Packet Tracer."""
    return (
        "Realiza esta actividad de Cisco Packet Tracer en mi equipo usando las herramientas del "
        "servidor packet-tracer. Empieza con iniciar_actividad, toma una captura para ver el estado, "
        "configura cada dispositivo, verifica con show y ping, y captura cada evidencia con un "
        "nombre claro. Al final genera el informe.\n\nInstrucciones de la actividad:\n"
        f"{instrucciones}"
    )


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
