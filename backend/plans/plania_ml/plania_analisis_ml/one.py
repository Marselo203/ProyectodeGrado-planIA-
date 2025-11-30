# test_single.py
import torch
import matplotlib.pyplot as plt
from plans.plania_ml.plania_analisis_ml.EJEMPLO import FloorplanPostprocessor

def test_single_image():
    # Configuración
    MODEL_PATH = "checkpoints/model_best_val_loss_var.pth"
    DATA_FOLDER = "plania_analisis_ml/data/"
    DATA_FILE = "test.txt"
    
    # Inicializar
    postprocessor = FloorplanPostprocessor(MODEL_PATH)
    postprocessor.load_data(DATA_FOLDER, DATA_FILE)
    
    # Obtener una muestra
    sample = postprocessor.get_next_sample()
    if sample is None:
        print("No se encontraron muestras")
        return
    
    # Procesar
    image = sample['image'].to(postprocessor.device)
    prediction = postprocessor.predict(image)
    
    # Mostrar resultados
    postprocessor.plot_comparison(sample, prediction)
    
    # Calcular métricas
    metrics = postprocessor.calculate_metrics(prediction, sample['label'])
    print("Métricas:")
    for key, value in metrics.items():
        print(f"  {key}: {value:.4f}")

if __name__ == "__main__":
    test_single_image()