# MCP de Cisco Packet Tracer

Servidor MCP que permite a Claude (en Claude Desktop) **hacer prácticas de Packet Tracer en tu PC
mientras tú sigues usando el equipo**. Lee las instrucciones que le das, en texto o con capturas del
enunciado. Luego configura los dispositivos (VLANs, troncales, enrutamiento inter-VLAN, DHCP,
OSPF...), verifica y **toma capturas como evidencia**. Al final redacta el **informe técnico**,
en Word (.docx) o LaTeX (.tex).

## Solo controla Packet Tracer

El MCP solo ve y controla las ventanas de Cisco Packet Tracer (proceso `PacketTracer.exe`):

| Acción | Cómo lo hace | ¿Te interrumpe? |
|---|---|---|
| Capturas | Saca la imagen de la propia ventana de Packet Tracer o del dispositivo (R1, S1, PC0), **aunque esté detrás de otras ventanas**. Nunca captura el escritorio ni otras aplicaciones. | No |
| Comandos de CLI y texto | Los manda como mensajes de Windows directo a la ventana del dispositivo. No mueve el mouse, no usa tu teclado y **no toca tu portapapeles**. | No |
| Clics (abrir un dispositivo, pestaña CLI) | Primero lo intenta en segundo plano. Si Packet Tracer no reacciona, lo repite en modo **rápido**: la ventana sale al frente medio segundo, hace el clic y te devuelve el foco y el mouse. | Solo ese instante, si hace falta |
| Arrastrar (colocar equipos) | Modo rápido. | Ese instante |

Otras ventanas no se pueden listar, capturar ni controlar desde el MCP: si Claude pide una
ventana que no es de Packet Tracer, la herramienta devuelve un error.

Para que funcione bien:

- Deja Packet Tracer **abierto** (puede estar detrás de tus otras ventanas). Si lo minimizas, el
  MCP lo restaura al fondo sin quitarte el foco.
- Las ventanas de los dispositivos pueden quedarse abiertas detrás.
- Si en tu versión de Packet Tracer los comandos no aparecen en la consola, pide a Claude que
  haga clic dentro del área negra de la CLI y reintente. Si siguen sin aparecer, que use
  `modo="primer_plano"` (trae la ventana, escribe y te devuelve el foco).

## Requisitos

- Windows 10/11 con **Cisco Packet Tracer** instalado (8.x o 9.x)
- **Python 3.10+** (al instalarlo marca "Add python.exe to PATH")
- **Claude Desktop** (el MCP tiene que correr en el mismo PC que Packet Tracer)
- Opcional, para el informe en LaTeX compilado a PDF: **MiKTeX** o **TeX Live**

## Instalación

Abre PowerShell en la carpeta del proyecto:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -e .
```

O haz doble clic en `instalar.bat`, que hace lo mismo y muestra la configuración para Claude.
Si ya tenías la versión anterior instalada, vuelve a ejecutar `pip install -e .` (ya no hacen
falta pyautogui, pyperclip ni pygetwindow).

## Conectarlo a Claude Desktop

En Claude Desktop ve a **Configuración → Desarrollador → Editar configuración** y añade lo siguiente
en `claude_desktop_config.json`. Cambia la ruta por la de tu carpeta:

```json
{
  "mcpServers": {
    "packet-tracer": {
      "command": "C:\\Users\\TU_USUARIO\\packet-tracer-mcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "pt_mcp"],
      "env": {
        "PT_MCP_CARPETA": "C:\\Users\\TU_USUARIO\\Documents\\PacketTracer_Capturas"
      }
    }
  }
}
```

Reinicia Claude Desktop. En el botón de herramientas aparecerá **packet-tracer**.

### Variables opcionales (`env`)

| Variable | Para qué | Por defecto |
|---|---|---|
| `PT_MCP_CARPETA` | Dónde guardar capturas e informes | `Documentos\PacketTracer_Capturas` |
| `PT_MCP_CLICS` | `auto`, `segundo_plano` o `rapido` | `auto` |
| `PT_MCP_TECLADO` | `segundo_plano` o `primer_plano` | `segundo_plano` |
| `PT_MCP_PROCESOS` | Nombres del ejecutable de Packet Tracer | `PacketTracer.exe,...` |
| `PT_MCP_ANCHO_CAPTURA` | Ancho de la imagen que ve Claude | `1400` |
| `PT_MCP_CORREO` | Tu correo para la API de Crossref (recomendado por Crossref) | — |
| `SCOPUS_API_KEY` | Clave de Elsevier para añadir el Scopus ID a cada referencia | — |

## Uso

1. Abre tu archivo `.pkt` en Packet Tracer.
2. En Claude Desktop escribe algo como:

> Haz esta práctica en Packet Tracer y toma capturas de cada verificación:
> S1 con VLAN 10 VENTAS (Fa0/1-10), VLAN 20 RRHH (Fa0/11-20), troncal Gi0/1 hacia R1.
> R1 router-on-a-stick en G0/0: VLAN 10 192.168.10.1/24, VLAN 20 192.168.20.1/24.
> PC0 192.168.10.10, PC1 192.168.20.10. Comprueba ping entre PCs.

3. Sigue con lo tuyo. Claude configura en segundo plano.
4. Al terminar, Claude te pregunta si el informe lleva **Resumen/Abstract** y si lo quieres en
   **Word o LaTeX**, y lo genera.

También puedes **adjuntar capturas del enunciado o de la tabla de direccionamiento**. Con los
prompts `realizar_actividad` y `redactar_informe` del menú del MCP tienes las plantillas listas.

## El informe

| Elemento | Formato |
|---|---|
| Fuente | Times New Roman en todo el documento |
| Títulos principales (1, 2, 3...) | 16 pt, negrita, MAYÚSCULAS |
| Subtítulos (2.1, 2.2...) | 14 pt, negrita |
| Cuerpo | 12 pt, justificado, interlineado 1.15 (o 1.5) |
| Resumen / Abstract (opcional) | 10 pt, justificado, con Palabras clave y Keywords |
| Portada | No lleva: el documento empieza con el título |
| Paginación | Pie de página, número correlativo a la derecha (o centrado) |
| Figuras | Centradas, en línea con el texto, leyenda debajo: **Figura X:** Descripción. |
| Tablas | Título encima: **Tabla X:** Descripción. |
| Citas | Estilo IEEE en el texto: [1], [2] |
| Referencias | REFERENCIAS BIBLIOGRÁFICAS con autores, título, revista/conferencia, año, ISBN/ISSN, DOI y Scopus ID |

Estructura: título → Resumen/Abstract (opcional) → 1. Introducción → 2. Objetivos → 3. Marco
teórico → 4. Topología y direccionamiento → 5. Desarrollo de la práctica (por dispositivo, con la
tabla de comandos y la captura) → 6. Verificación y pruebas → 7. Análisis de resultados →
8. Conclusiones → 9. Recomendaciones → Referencias bibliográficas. Las secciones sin contenido
se omiten y la numeración se ajusta sola.

En Word la numeración de figuras y tablas usa campos `SEQ`, así que puedes insertar una
**Tabla de ilustraciones** desde *Referencias → Insertar tabla de ilustraciones*. En LaTeX, si
tienes MiKTeX o TeX Live, también se genera el PDF.

**Referencias.** Claude solo usa fuentes indexadas o certificadas (Scopus, IEEE Xplore, WoS,
ACM, SciELO, Redalyc, ScienceDirect, SpringerLink, Wiley, normas ISO/IEC/IEEE). Con
`buscar_referencias` y `referencia_por_doi` obtiene los metadatos reales desde Crossref; no
inventa DOI, ISBN ni enlaces. `generar_informe` devuelve **avisos de calidad**: referencias sin
DOI/ISBN, libros sin ISBN, citas [n] sin referencia o referencias que no se citan.

## Herramientas incluidas

| Grupo | Herramientas |
|---|---|
| Actividad | `iniciar_actividad`, `registrar_paso`, `agregar_tabla`, `generar_informe` |
| Referencias | `buscar_referencias`, `referencia_por_doi` |
| Ventanas de Packet Tracer | `capturar_pantalla`, `listar_ventanas`, `seleccionar_ventana` |
| Mouse/teclado | `clic`, `arrastrar`, `desplazar`, `presionar_teclas`, `escribir_texto`, `esperar` |
| CLI | `enviar_comandos_cli`, `verificar_dispositivo` |
| Configuración | `generar_config_switch_vlans`, `generar_router_on_a_stick`, `generar_switch_capa3`, `generar_interfaces_router`, `generar_dhcp`, `generar_enrutamiento` (estática/OSPF/RIP/EIGRP), `generar_config_basica` (contraseñas, banner, SSH), `generar_comandos_pc`, `comandos_verificacion` |

## Consejos y solución de problemas

- **Los clics salen en modo rápido siempre**: es normal en algunas versiones de Packet Tracer;
  tras dos intentos fallidos en segundo plano, el MCP usa directamente el modo rápido. Solo afecta
  a los clics; los comandos siguen yendo en segundo plano.
- **La captura sale negra**: el MCP lo detecta y captura la ventana trayéndola un instante al
  frente (solo el rectángulo de Packet Tracer).
- **Los comandos no aparecen**: haz que Claude haga clic dentro de la consola (área negra) y
  reintente; como último recurso, `modo="primer_plano"`.
- Las ventanas de cada dispositivo se llaman como el dispositivo (`R1`, `S1`, `PC0`). Con
  `listar_ventanas` ves cuáles están abiertas.
- Switches 3560/3650 necesitan `encapsulacion_dot1q=True` en los troncales (el generador de capa 3 ya lo hace).
- Las PCs se configuran desde **Desktop → Command Prompt** (`ipconfig IP MÁSCARA GATEWAY`) o desde **IP Configuration**.

## Pruebas

```powershell
.\.venv\Scripts\pip install pytest
.\.venv\Scripts\python -m pytest tests
.\.venv\Scripts\python tests\probar_servidor.py
```
