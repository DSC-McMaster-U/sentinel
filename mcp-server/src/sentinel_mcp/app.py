from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from mcp.server import MCPServer

from sentinel_mcp.adapters.github import GitHubAdapter


@dataclass
class AppContext:
    github: GitHubAdapter


@asynccontextmanager
async def app_lifespan(
    server: MCPServer[AppContext],
) -> AsyncIterator[AppContext]:
    async with GitHubAdapter() as github:
        yield AppContext(github=github)


mcp = MCPServer("sentinel-mcp", lifespan=app_lifespan)
