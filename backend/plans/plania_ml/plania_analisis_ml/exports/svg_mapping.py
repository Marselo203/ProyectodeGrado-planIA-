# backend/plans/plania_ml/plania_analisis_ml/export/svg_mapping.py
# Mapea IDs de tu label_map hacia (grupo, subclase) para el SVG.
# AJUSTA los enteros a tus IDs REALES.
CLASS_ID_2_SVG = {
    # Rooms (según plotting.py de tu repo)
    1:   ('Space', 'Outdoor'),
    2:   ('Wall',  'External'),
    3:   ('Space', 'Dining'),       # si prefieres 'Kitchen' usa ('Space','Kitchen')
    4:   ('Space', 'LivingRoom'),
    5:   ('Space', 'Bedroom'),
    6:   ('Space', 'Undefined'),    # o 'Bath' si lo tienes en tu vocabulario SVG
    7:   ('Space', 'Undefined'),    # Entry
    8:   ('Railing', 'Railing'),
    9:   ('Space', 'Undefined'),    # Storage
    10:  ('Space', 'Undefined'),    # Garage
    11:  ('Space', 'Undefined'),    # Undefined

    # Íconos superpuestos (IDs “altos” que definimos en build_label_map_for_svg)
    100: ('Door',   'Swing'),
    101: ('Window', 'Regular'),
}
