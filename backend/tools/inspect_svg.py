# tools/inspect_svg.py
from pathlib import Path
from lxml import etree
import re, collections

LABEL_ATTRS = ["inkscape:label","label","class","id","data-label","data-category","title"]
def main(svg_path):
    tree = etree.parse(str(svg_path))
    root = tree.getroot()
    keys = collections.Counter()
    labels = collections.Counter()
    styles = collections.Counter()
    for el in root.iter():
        for k in el.keys(): keys[k]+=1
        for a in LABEL_ATTRS:
            v = el.get(a)
            if v: labels[v.strip().lower()] += 1
        st = el.get("style")
        if st: styles[st] += 1
    print("Atributos más comunes:", keys.most_common(20))
    print("\nLabels detectados (muestra):", labels.most_common(30))
    print("\nEjemplo de estilos (muestra):")
    for s,_ in list(styles.most_common(10)):
        print("  ", s[:160])
if __name__ == "__main__":
    import sys
    main(Path(sys.argv[1]))
