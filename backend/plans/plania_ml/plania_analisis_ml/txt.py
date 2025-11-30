# fix_duplicate_filenames.py
import os

def remove_filename_from_paths(data_folder, input_file="test_new.txt", output_file="test_final.txt"):
    """Remover el nombre de archivo de las rutas, dejando solo los directorios"""
    
    input_path = os.path.join(data_folder, input_file)
    output_path = os.path.join(data_folder, output_file)
    
    if not os.path.exists(input_path):
        print(f"❌ No existe: {input_path}")
        return False
    
    print(f"Leyendo archivo: {input_path}")
    
    with open(input_path, 'r') as f_in:
        lines = f_in.readlines()
    
    fixed_lines = []
    
    for i, line in enumerate(lines):
        line = line.strip()
        
        if not line:
            continue
            
        # Remover el nombre del archivo, dejando solo el directorio
        if line.endswith('F1_scaled.png'):
            line = os.path.dirname(line)
            print(f"Línea {i+1}: 📁 Convertido a directorio: {line}")
        elif line.endswith(('.png', '.jpg', '.jpeg')):
            line = os.path.dirname(line)
            print(f"Línea {i+1}: 📁 Convertido a directorio: {line}")
        else:
            print(f"Línea {i+1}: ✅ Ya es directorio: {line}")
        
        fixed_lines.append(line + '\n')
    
    # Guardar archivo corregido
    with open(output_path, 'w') as f_out:
        f_out.writelines(fixed_lines)
    
    print(f"\n✅ Archivo corregido: {output_path}")
    print(f"📄 Total de rutas: {len(fixed_lines)}")
    
    # Verificar algunas rutas
    print("\n🔍 Verificando primeras rutas:")
    for i, line in enumerate(fixed_lines[:5]):
        test_path = os.path.join(data_folder, line.strip(), "F1_scaled.png")
        exists = "✅" if os.path.exists(test_path) else "❌"
        print(f"  {i+1}: {exists} {line.strip()}/F1_scaled.png")
    
    return True

# Uso
if __name__ == "__main__":
    DATA_FOLDER = "plania_analisis_ml/data"
    remove_filename_from_paths(DATA_FOLDER)