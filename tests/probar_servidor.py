"""Arranca el servidor por stdio, lista herramientas y llama a un generador."""
import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    params = StdioServerParameters(command=sys.executable, args=["-m", "pt_mcp"])
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            print(len(tools.tools), "herramientas:", ", ".join(t.name for t in tools.tools))
            res = await s.call_tool("generar_router_on_a_stick", {
                "interfaz_fisica": "g0/0", "hostname": "R1",
                "subinterfaces": [{"vlan": 10, "ip": "192.168.10.1/24"},
                                  {"vlan": 20, "ip": "192.168.20.1/24"}]})
            print(res.content[0].text)
            prompts = await s.list_prompts()
            print("prompts:", [p.name for p in prompts.prompts])


asyncio.run(main())
