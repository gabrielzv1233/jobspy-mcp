import argparse
from mcp.server.transport_security import TransportSecuritySettings

from jobspy_mcp.server import mcp


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="jobspy-mcp",
        description="JobSpy MCP server",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse", "streamable-http"],
        default="stdio",
        help="Transport to use (default: stdio)",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host to bind for SSE/HTTP transports (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port to bind for SSE/HTTP transports (default: 8000)",
    )

    parser.add_argument(
        "--allowed-host",
        action="append",
        default=[],
        help="Additional permitted HTTP Host header (repeatable).",
    )
    parser.add_argument(
        "--allowed-origin",
        action="append",
        default=[],
        help="Additional permitted HTTP Origin header (repeatable).",
    )
    args = parser.parse_args()

    if args.transport == "stdio":
        mcp.run(transport="stdio")
    else:
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        if args.transport == "streamable-http":
            default_hosts = ["localhost:*", "127.0.0.1:*"]
            default_origins = ["http://localhost:*", "http://127.0.0.1:*"]
            # Explicitly allow the external host; never disable the protection.
            mcp.settings.transport_security = TransportSecuritySettings(
                enable_dns_rebinding_protection=True,
                allowed_hosts=default_hosts + args.allowed_host,
                allowed_origins=default_origins + args.allowed_origin,
            )
        mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
