"""CLI interface for the Semantic Scholar MCP Server."""

import logging
import anyio
import click
import uvicorn
from mcp.server.stdio import stdio_server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.applications import Starlette
from starlette.routing import Mount

from .server import SemanticScholarServer


@click.group()
@click.version_option()
def cli() -> None:
    """Semantic Scholar MCP Server - A Model Context Protocol server for Semantic Scholar."""
    pass


@cli.command()
@click.argument("transport", type=click.Choice(["stdio", "http"]), default="stdio")
@click.option(
    "--port",
    type=int,
    default=8000,
    help="Port to bind the HTTP server to (default: 8000, only used with 'http' transport)",
)
@click.option(
    "--host",
    default="127.0.0.1",
    help="Host to bind the HTTP server to (default: 127.0.0.1, only used with 'http' transport)",
)
@click.option(
    "--debug",
    is_flag=True,
    help="Enable debug mode with additional logging",
)
@click.option(
    "--api-key",
    envvar="SEMANTIC_SCHOLAR_API_KEY",
    help="Semantic Scholar API key (can also be set via SEMANTIC_SCHOLAR_API_KEY environment variable)",
)
def serve(
    transport: str,
    port: int,
    host: str,
    debug: bool,
    api_key: str | None,
) -> None:
    """Start the MCP server with specified transport."""

    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    if debug:
        logging.debug("Debug mode enabled")

    if api_key:
        logging.info("Semantic Scholar API key configured")
    else:
        logging.warning(
            "No Semantic Scholar API key found (SEMANTIC_SCHOLAR_API_KEY not set)"
        )

    server_instance = SemanticScholarServer(api_key=api_key)

    if transport == "http":
        logging.info("Starting HTTP server on http://%s:%s", host, port)

        session_manager = StreamableHTTPSessionManager(
            app=server_instance.server,
            event_store=None,
            json_response=True,
            stateless=True,
        )

        async def handle_streamable_http(scope, receive, send):
            await session_manager.handle_request(scope, receive, send)

        starlette_app = Starlette(
            debug=debug,
            routes=[Mount("/mcp", app=handle_streamable_http)],
        )

        uvicorn.run(starlette_app, host=host, port=port)

    else:  # stdio
        logging.info("Starting Semantic Scholar MCP Server (stdio mode)")
        logging.info("Waiting for MCP client connection")

        async def async_main() -> None:
            async with stdio_server() as (read_stream, write_stream):
                await server_instance.server.run(
                    read_stream,
                    write_stream,
                    server_instance.server.create_initialization_options(),
                )

        anyio.run(async_main)


@click.group()
@click.option(
    "--api-key",
    envvar="SEMANTIC_SCHOLAR_API_KEY",
    help="Semantic Scholar API key (can also be set via SEMANTIC_SCHOLAR_API_KEY environment variable)",
)
@click.pass_context
def tools(ctx: click.Context, api_key: str | None) -> None:
    """MCP tools for interacting with Semantic Scholar."""
    ctx.ensure_object(dict)
    ctx.obj["api_key"] = api_key


@tools.command("list")
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["text", "json", "table"]),
    default="json",
    help="Output format (default: json)",
)
@click.option(
    "--verbose",
    "-v",
    is_flag=True,
    help="Show detailed information about each tool including schemas and examples",
)
def list_tools(output_format: str, verbose: bool) -> None:
    """List all available MCP tools provided by the server."""

    tools_data = [
        {
            "name": "search_paper",
            "description": "Search for papers using Semantic Scholar",
            "input_schema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "fields": {"type": "string"},
                    "limit": {"type": "integer"},
                    "offset": {"type": "integer"},
                    "year": {"type": "string"},
                    "fieldsOfStudy": {"type": "string"},
                    "openAccessPdf": {"type": "boolean"},
                },
                "required": ["query"],
            },
        },
        {
            "name": "get_paper",
            "description": "Get detailed information about a specific paper",
            "input_schema": {
                "type": "object",
                "properties": {
                    "paper_id": {"type": "string"},
                    "fields": {"type": "string"},
                },
                "required": ["paper_id"],
            },
        },
        {
            "name": "get_authors",
            "description": "Get authors information for a specific paper",
            "input_schema": {
                "type": "object",
                "properties": {
                    "paper_id": {"type": "string"},
                    "fields": {"type": "string"},
                    "limit": {"type": "integer"},
                    "offset": {"type": "integer"},
                },
                "required": ["paper_id"],
            },
        },
        {
            "name": "get_citation",
            "description": "Get citation information in various formats",
            "input_schema": {
                "type": "object",
                "properties": {
                    "paper_id": {"type": "string"},
                    "format": {"type": "string"},
                },
                "required": ["paper_id"],
            },
        },
    ]

    if output_format == "json":
        import json

        click.echo(json.dumps(tools_data, indent=2))
        return

    for tool in tools_data:
        click.echo(f"{tool['name']}: {tool['description']}")

        if verbose:
            click.echo(f"  Input schema: {tool['input_schema']}")
        click.echo()


def _get_server_instance(api_key: str | None = None) -> SemanticScholarServer:
    """Get a server instance for tool testing."""
    return SemanticScholarServer(api_key=api_key)


@tools.command("search_paper")
@click.argument("query", required=True)
@click.option("--fields", default="paperId,title,abstract,authors,year,citationCount")
@click.option("--limit", type=int, default=10)
@click.option("--offset", type=int, default=0)
@click.option("--year")
@click.option("--fields-of-study")
@click.option("--open-access-pdf", is_flag=True)
@click.pass_context
def search_paper(
    ctx: click.Context,
    query: str,
    fields: str,
    limit: int,
    offset: int,
    year: str | None,
    fields_of_study: str | None,
    open_access_pdf: bool,
) -> None:
    """Search for papers using Semantic Scholar."""

    async def run() -> None:
        server = _get_server_instance(api_key=ctx.obj.get("api_key"))

        args = {
            "query": query,
            "fields": fields,
            "limit": limit,
            "offset": offset,
        }
        if year:
            args["year"] = year
        if fields_of_study:
            args["fieldsOfStudy"] = fields_of_study
        if open_access_pdf:
            args["openAccessPdf"] = True

        results = await server._handle_search_paper(args)
        for result in results:
            click.echo(result.text)

    anyio.run(run)


@tools.command("get_paper")
@click.argument("paper_id", required=True)
@click.option(
    "--fields",
    default="paperId,title,abstract,authors,year,citationCount",
)
@click.pass_context
def get_paper(ctx: click.Context, paper_id: str, fields: str) -> None:
    """Get detailed information about a specific paper."""

    async def run() -> None:
        server = _get_server_instance(api_key=ctx.obj.get("api_key"))
        results = await server._handle_get_paper(
            {"paper_id": paper_id, "fields": fields}
        )
        for result in results:
            click.echo(result.text)

    anyio.run(run)


@tools.command("get_authors")
@click.argument("paper_id", required=True)
@click.option("--fields", default="authorId,name,affiliations,citationCount,hIndex")
@click.option("--limit", type=int, default=100)
@click.option("--offset", type=int, default=0)
@click.pass_context
def get_authors(
    ctx: click.Context, paper_id: str, fields: str, limit: int, offset: int
) -> None:
    """Get authors information for a specific paper."""

    async def run() -> None:
        server = _get_server_instance(api_key=ctx.obj.get("api_key"))
        results = await server._handle_get_authors(
            {"paper_id": paper_id, "fields": fields, "limit": limit, "offset": offset}
        )
        for result in results:
            click.echo(result.text)

    anyio.run(run)


@tools.command("get_citation")
@click.argument("paper_id", required=True)
@click.option(
    "--format",
    "citation_format",
    type=click.Choice(["bibtex", "apa", "mla", "chicago"]),
    default="bibtex",
)
@click.pass_context
def get_citation(ctx: click.Context, paper_id: str, citation_format: str) -> None:
    """Get citation information in various formats."""

    async def run() -> None:
        server = _get_server_instance(api_key=ctx.obj.get("api_key"))
        results = await server._handle_get_citation(
            {"paper_id": paper_id, "format": citation_format}
        )
        for result in results:
            click.echo(result.text)

    anyio.run(run)


cli.add_command(tools)


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
