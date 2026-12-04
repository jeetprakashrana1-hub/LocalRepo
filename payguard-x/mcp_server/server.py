"""Read-only MCP tools for PayGuard X synthetic VMS/POS records.

Run from the payguard-x project root with the backend virtual environment's Python. Exposes read-only tools over Streamable HTTP at http://127.0.0.1:8001/mcp.
"""
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("payguard-synthetic-systems")

VMS = {
    "VND-1001": "ACCT-4812",
    "VND-1002": "ACCT-9920",
    "VND-1003": "ACCT-1138",
}
POS = {
    "VND-1001": "ACCT-4812",
    "VND-1002": "ACCT-4812",
    "VND-1003": "ACCT-1138",
}

@mcp.tool()
def read_vms_vendor_record(vendor_id: str) -> dict:
    """Read a synthetic vendor-master bank account by vendor ID. Read-only."""
    if vendor_id not in VMS:
        return {"found": False, "vendor_id": vendor_id, "source": "synthetic_vms"}
    return {"found": True, "vendor_id": vendor_id,
            "account": VMS[vendor_id], "source": "synthetic_vms"}

@mcp.tool()
def read_pos_vendor_record(vendor_id: str) -> dict:
    """Read a synthetic payment-operations bank account by vendor ID. Read-only."""
    if vendor_id not in POS:
        return {"found": False, "vendor_id": vendor_id, "source": "synthetic_pos"}
    return {"found": True, "vendor_id": vendor_id,
            "account": POS[vendor_id], "source": "synthetic_pos"}

if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="127.0.0.1", port=8001)
