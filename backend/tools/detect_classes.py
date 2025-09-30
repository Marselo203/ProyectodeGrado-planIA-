from lxml import etree

def extract_classes_from_svg(svg_file_path):
    try:
        # Parse the SVG file
        tree = etree.parse(svg_file_path)
        root = tree.getroot()

        # Create a set to store unique class names
        classes = set()

        # Iterate through all elements in the SVG and extract 'class' attributes
        for element in root.iter():
            class_name = element.get("id")
            if class_name:
                # Split class names if they are multiple (space-separated)
                class_names = class_name.split()
                for name in class_names:
                    classes.add(name)  # Add each class name to the set

        # Print the extracted classes
        print(f"Clases encontradas en el SVG:")
        for class_name in sorted(classes):
            print(f"- {class_name}")

    except Exception as e:
        print(f"Error al procesar el SVG {svg_file_path}: {e}")

# Ruta al archivo SVG
svg_file = 'cubicasa5k/cubicasa5k/high_quality_architectural/1/model.svg'  # Cambia esto con tu ruta
extract_classes_from_svg(svg_file)
