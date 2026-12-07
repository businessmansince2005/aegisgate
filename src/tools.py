from jsonschema import validate, ValidationError

TOOL_SCHEMAS = {
    "refund": {"type":"object","properties":{"amount":{"type":"number","minimum":0,"maximum":500},"order_id":{"type":"string","maxLength":80}},"required":["amount"],"additionalProperties":False},
    "query_readonly": {"type":"object","properties":{"query":{"type":"string","minLength":1,"maxLength":2000}},"required":["query"],"additionalProperties":False},
}
TOOL_SCHEMAS["sql_readonly_query"] = TOOL_SCHEMAS["query_readonly"]

def validate_tool_arguments(name, arguments):
    schema = TOOL_SCHEMAS.get(name)
    if schema is None:
        raise ValueError("tool has no registered schema")
    validate(instance=arguments, schema=schema)
    if name in {"query_readonly", "sql_readonly_query"}:
        import re
        query = arguments["query"].strip()
        if not re.match(r"(?is)^select\b", query) or re.search(r"(?is);|--|/\*|\b(insert|update|delete|drop|alter|truncate|create|grant|revoke)\b", query):
            raise ValueError("read-only query rejected")
