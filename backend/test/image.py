from PIL import Image
import argparse

def reducir_resolucion(imagen_path, salida_path, escala, metodo_remuestreo):
    """
    Reduce la resolución de una imagen según los parámetros especificados.
    
    Args:
        imagen_path (str): Ruta de la imagen original
        salida_path (str): Ruta donde se guardará la imagen reducida
        escala (float): Factor de escala (ej. 0.5 para reducir a la mitad)
        metodo_remuestreo (str): Método de remuestreo ('nearest', 'bilinear', 'bicubic', 'lanczos')
    """
    # Mapeo de métodos de remuestreo
    metodos = {
        'nearest': Image.NEAREST,
        'bilinear': Image.BILINEAR,
        'bicubic': Image.BICUBIC,
        'lanczos': Image.LANCZOS
    }
    
    # Abrir imagen original
    with Image.open(imagen_path) as img:
        # Calcular nuevas dimensiones
        ancho_original, alto_original = img.size
        nuevo_ancho = int(ancho_original * escala)
        nuevo_alto = int(alto_original * escala)
        
        print(f"Resolución original: {ancho_original} x {alto_original}")
        print(f"Nueva resolución: {nuevo_ancho} x {nuevo_alto}")
        print(f"Factor de escala: {escala}")
        print(f"Método de remuestreo: {metodo_remuestreo}")
        
        # Aplicar redimensionamiento
        img_reducida = img.resize(
            (nuevo_ancho, nuevo_alto),
            resample=metodos[metodo_remuestreo]
        )
        
        # Guardar imagen resultante
        img_reducida.save(salida_path)
        print(f"Imagen guardada en: {salida_path}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Reducir resolución de imagen')
    parser.add_argument('--input', type=str, required=True, help='Ruta de la imagen original')
    parser.add_argument('--output', type=str, required=True, help='Ruta de salida para la imagen reducida')
    parser.add_argument('--escala', type=float, required=True, help='Factor de escala (ej. 0.5 para 50%%)')
    parser.add_argument('--metodo', type=str, default='lanczos', choices=['nearest', 'bilinear', 'bicubic', 'lanczos'], help='Método de remuestreo (por defecto: lanczos)')
    
    args = parser.parse_args()
    
    reducir_resolucion(
        imagen_path=args.input,
        salida_path=args.output,
        escala=args.escala,
        metodo_remuestreo=args.metodo
    )