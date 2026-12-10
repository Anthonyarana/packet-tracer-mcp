# MCP de Cisco Packet Tracer

Servidor MCP que permite a Claude (en Claude Desktop) **hacer prácticas de Packet Tracer en tu PC**.
Lee las instrucciones que le das, en texto o con capturas del enunciado. Luego configura los dispositivos (VLANs, troncales,
enrutamiento inter-VLAN, DHCP, OSPF...), verifica y **toma capturas como evidencia**. Al final
genera un informe Word con todo.

## Cómo funciona

Packet Tracer no tiene una API pública para configurarlo desde fuera, así que el servidor maneja
la interfaz como lo harías tú:

1. Toma una captura de pantalla y se la pasa a Claude, que "ve" la topología.
2. Claude hace clic en el dispositivo y en la pestaña **CLI**.
3. Pega los comandos línea por línea (por portapapeles, así no falla con teclado en español).
4. Ejecuta los `show` de verificación y los `ping`, y captura cada resultado.
5. Guarda todas las capturas en `Documentos\PacketTracer_Capturas\<actividad>\` y genera `Informe_<actividad>.docx`.

## Requisitos

- Windows 10/11 con **Cisco Packet Tracer** instalado (8.x recomendado)
- **Python 3.10+** (al instalarlo marca "Add python.exe to PATH")
- **Claude Desktop** (el MCP tiene que correr en el mismo PC que Packet Tracer)

## Instalación

Abre PowerShell en la carpeta del proyecto:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -e .
```

O haz doble clic en `instalar.bat`, que hace lo mismo y muestra la configuración para Claude.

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

## Uso

1. Abre tu archivo `.pkt` en Packet Tracer (déjalo visible, sin otras ventanas encima).
2. En Claude Desktop escribe algo como:

> Haz esta práctica en Packet Tracer y toma capturas de cada verificación:
> S1 con VLAN 10 VENTAS (Fa0/1-10), VLAN 20 RRHH (Fa0/11-20), troncal Gi0/1 hacia R1.
> R1 router-on-a-stick en G0/0: VLAN 10 192.168.10.1/24, VLAN 20 192.168.20.1/24.
> PC0 192.168.10.10, PC1 192.168.20.10. Comprueba ping entre PCs.

También puedes **adjuntar capturas del enunciado o de la tabla de direccionamiento**. Claude las lee
y las convierte en la configuración. Con el prompt `realizar_actividad` del menú del MCP tienes
la plantilla lista.

## Herramientas incluidas

| Grupo | Herramientas |
|---|---|
| Actividad | `iniciar_actividad`, `registrar_paso`, `generar_informe` |
| Pantalla | `capturar_pantalla`, `listar_ventanas`, `enfocar_ventana` |
| Mouse/teclado | `clic`, `arrastrar`, `desplazar`, `presionar_teclas`, `escribir_texto`, `esperar` |
| CLI | `enviar_comandos_cli`, `verificar_dispositivo` |
| Configuración | `generar_config_switch_vlans`, `generar_router_on_a_stick`, `generar_switch_capa3`, `generar_interfaces_router`, `generar_dhcp`, `generar_enrutamiento` (estática/OSPF/RIP/EIGRP), `generar_config_basica` (contraseñas, banner, SSH), `generar_comandos_pc`, `comandos_verificacion` |

## Consejos y solución de problemas

- **Para abortar**: mueve el mouse rápido a una esquina de la pantalla (failsafe de pyautogui).
- **No toques el mouse ni el teclado** mientras Claude está escribiendo comandos.
- Si el pegado no funciona en la CLI, pide que use `modo="teclear"`.
- Si los clics caen desviados con el escalado de Windows (125 %, 150 %), prueba a poner la pantalla al 100 %.
  También puedes ajustar `PT_MCP_ANCHO_CAPTURA` (por defecto 1400 px).
- La ventana de cada dispositivo se llama como el dispositivo (`R1`, `S1`, `PC0`). Con
  `listar_ventanas` ves cuáles están abiertas.
- Switches 3560/3650 necesitan `encapsulacion_dot1q=True` en los troncales (el generador de capa 3 ya lo hace).
- Las PCs se configuran desde **Desktop → Command Prompt** (`ipconfig IP MÁSCARA GATEWAY`) o desde **IP Configuration**.

## Pruebas

```powershell
.\.venv\Scripts\pip install pytest
.\.venv\Scripts\python -m pytest tests
.\.venv\Scripts\python tests\probar_servidor.py
```
