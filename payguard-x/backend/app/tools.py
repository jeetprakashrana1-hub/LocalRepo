"""Synthetic VMS and POS read interfaces.

These are deterministic synthetic systems, not real vendor-master or payment
systems. Each tool is read-only and callable independently. Failure injection is
available for reproducible recovery tests.
"""

VMS_RECORDS = {
    "VND-1001": "ACCT-4812",
    "VND-1002": "ACCT-9920",
    "VND-1003": "ACCT-1138",
}
POS_RECORDS = {
    "VND-1001": "ACCT-4812",
    "VND-1002": "ACCT-4812",
    "VND-1003": "ACCT-1138",
}

VENDOR_DIRECTORY = {
    "VND-1001": "Meridian Precision Ltd",
    "VND-1002": "Northstar Components",
    "VND-1003": "Cobalt Logistics",
}


class ToolError(Exception):
    """Typed tool failure carrying a stable machine-readable code."""

    def __init__(self, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


class VMS:
    name = "VMS"

    def __init__(self):
        self.records = dict(VMS_RECORDS)
        self.fail = set()       # one-shot timeout injection per case
        self.hard_fail = set()  # persistent outage injection (case_id or vendor_id)

    def read(self, vendor_id: str, case_id: str = None) -> str:
        if case_id and case_id in self.hard_fail or vendor_id in self.hard_fail:
            raise TimeoutError("Synthetic VMS outage (persistent)")
        if (case_id and case_id in self.fail) or vendor_id in self.fail:
            self.fail.discard(case_id)
            self.fail.discard(vendor_id)
            raise TimeoutError("Synthetic VMS timeout")
        if vendor_id not in self.records:
            raise ToolError("VMS_RECORD_MISSING", f"VMS has no vendor record for {vendor_id}")
        return self.records[vendor_id]


class POS:
    name = "POS"

    def __init__(self):
        self.records = dict(POS_RECORDS)
        self.fail = set()       # one-shot timeout injection per case
        self.hard_fail = set()  # persistent timeout injection per case

    def read(self, vendor_id: str, case_id: str) -> str:
        if case_id in self.hard_fail or vendor_id in self.hard_fail:
            raise TimeoutError("Synthetic POS timeout (persistent)")
        if case_id in self.fail or vendor_id in self.fail:
            self.fail.discard(case_id)
            self.fail.discard(vendor_id)
            raise TimeoutError("Synthetic POS timeout")
        if vendor_id not in self.records:
            raise ToolError("POS_RECORD_MISSING", f"POS has no vendor record for {vendor_id}")
        return self.records[vendor_id]
