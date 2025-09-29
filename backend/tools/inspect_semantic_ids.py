from pathlib import Path
from lxml import etree
import collections, sys

def main(svg_path):
    svg = Path(svg_path)
    ids = collections.Counter()
    tree = etree.parse(str(svg))
    root = tree.getroot()
    for el in root.iter():
        sid = el.get("semantic-id")
        if sid: ids[sid] += 1
    print("semantic-id -> count (top 40):")
    for k,v in ids.most_common(40):
        print(k, v)

if __name__ == "__main__":
    main(sys.argv[1])
