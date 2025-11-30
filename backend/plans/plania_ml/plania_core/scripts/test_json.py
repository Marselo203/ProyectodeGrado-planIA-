# scripts/peek_req_json.py
import json, sys
from plania_core.datasets.svgjson_dataset import _extract_room_counts, CLASS_ORDER
j = json.loads(open(sys.argv[1],"r",encoding="utf-8").read())
c = _extract_room_counts(j)
print("counts:", c)
v = [c.get(k,0.0) for k in CLASS_ORDER]
s = sum(v) or 1.0
print("vector:", [round(x/s,4) for x in v], "order:", CLASS_ORDER)
