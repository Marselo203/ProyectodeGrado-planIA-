# plania_core/scripts/inference.py
import torch
import torch.nn.functional as F
from ruamel.yaml import YAML
from pathlib import Path
import argparse
import numpy as np
import cv2
import matplotlib.pyplot as plt

# Importa los componentes de tu proyecto
from plania_core.datasets.svgjson_dataset import SvgJsonFloorDataset, CLASS_ORDER
from plania_core.models.plania_net import PlaniaNet
from plania_core.utils.plotting import register_custom_cmaps
from plania_core.datasets.class_definitions import FINAL_ROOM_CLASSES, FINAL_ICON_CLASSES, NUM_ROOM_CLASSES, NUM_ICON_CLASSES

def run_inference(config_path: str, checkpoint_path: str, sample_id: str, out_dir: str):
    """
    Carga un modelo entrenado, ejecuta la inferencia en una muestra específica del conjunto de test,
    y guarda las visualizaciones comparativas.
    """
    print("==============================================")
    print("=== INICIANDO SCRIPT DE INFERENCIA Y PRUEBA ===")
    print("==============================================")

    # --- 1. Cargar Configuración y Preparar Entorno ---
    print(f"\n[Paso 1/6] Cargando configuración desde '{config_path}'...")
    cfg = YAML(typ="safe").load(Path(config_path))
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f" -> Configuración cargada. Usando dispositivo: {device}")

    # --- 2. Cargar el Modelo Entrenado ---
    try:
        print(f"\n[Paso 2/6] Cargando modelo desde checkpoint '{checkpoint_path}'...")
        model_cfg = cfg["model"]
        # El req_dim se infiere, pero podemos poner un valor por defecto
        model = PlaniaNet(
            in_ch=cfg["data"].get("channels", 3),
            req_dim=len(cfg["data"].get("CLASS_ORDER", CLASS_ORDER)),
            num_room_classes=model_cfg.get("num_room_classes"),
            num_icon_classes=model_cfg.get("num_icon_classes"),
            heatmap_channels=model_cfg.get("heatmap_channels", 1),
            heads=model_cfg.get("heads", {}),
        ).to(device)

        checkpoint = torch.load(checkpoint_path, map_location=device)
        state_dict = checkpoint.get('model', checkpoint)
        # Manejar modelos entrenados con DDP (que tienen prefijo 'module.')
        if list(state_dict.keys())[0].startswith('module.'):
            state_dict = {k[7:]: v for k, v in state_dict.items()}
        
        model.load_state_dict(state_dict)
        model.eval()
        print(" -> Modelo cargado y en modo de evaluación.")
    except Exception as e:
        print(f" -> ERROR al cargar el modelo: {e}"); return

    # --- 3. Cargar la Muestra de Datos del Conjunto de Test ---
    try:
        print(f"\n[Paso 3/6] Cargando la muestra '{sample_id}' del conjunto de test...")
        data_cfg = cfg.get("data", {})
        model_cfg = cfg.get("model", {})
    
    # Prepara los argumentos de forma segura para evitar duplicados
        dataset_args = {
        "root": data_cfg["test_split"], # Usa la partición de test
        "H": data_cfg["H"],
        "W": data_cfg["W"],
        "require_gt": True, 
        "heads": model_cfg.get("heads", {}).keys()
    }
        extra_args = {k: v for k, v in data_cfg.items() if k not in dataset_args}
    
    # Crea la instancia del dataset con los argumentos combinados
        dataset = SvgJsonFloorDataset(**dataset_args, **extra_args)
    
        sample_idx = next((i for i, p in enumerate(dataset.samples) if p.name == sample_id), -1)
        if sample_idx == -1:
            raise FileNotFoundError(f"La muestra '{sample_id}' no se encontró en '{data_cfg['test_split']}'")
    
        sample = dataset[sample_idx]
        image_tensor = sample["image"].unsqueeze(0).to(device)
        req_tensor = sample["req"].unsqueeze(0).to(device)
        print(" -> Muestra cargada exitosamente.")
    except Exception as e:
        print(f" -> ERROR al cargar los datos: {e}"); return

    # --- 4. Ejecutar Inferencia ---
    print("\n[Paso 4/6] Ejecutando inferencia en el modelo...")
    with torch.no_grad():
        outputs = model(image_tensor, req_tensor)
    print(" -> Inferencia completada.")

    # --- 5. Post-procesar Salidas ---
    print("\n[Paso 5/6] Post-procesando y preparando visualizaciones...")
    target_size = (cfg["data"]["H"], cfg["data"]["W"])

    # Redimensionar y convertir a máscaras de numpy
    pred_masks = {}
    for key, tensor in outputs.items():
        if torch.is_tensor(tensor) and tensor.ndim == 4:
            resized = F.interpolate(tensor, size=target_size, mode='bilinear', align_corners=False)
            if "logits" in key:
                pred_masks[key.replace("_logits", "_mask")] = torch.argmax(resized, dim=1).squeeze().cpu().numpy()
            else: # Asumimos que son heatmaps
                pred_masks[key] = resized.squeeze().cpu().numpy()

    # --- 6. Generar y Guardar Visualizaciones ---
    # Preparar datos de Ground Truth para visualización
    gt_masks = {
        "room_seg_mask": sample.get("room_seg_target", torch.zeros(target_size)).cpu().numpy(),
        "icon_seg_mask": sample.get("icon_seg_target", torch.zeros(target_size)).cpu().numpy(),
        "heatmaps": sample.get("heatmaps", torch.zeros((2, *target_size))).cpu().numpy()
    }
    input_image_np = sample["image"].cpu().numpy().transpose(1, 2, 0)
    
    # Crear directorio de salida
    output_path = Path(out_dir) / f"sample_{sample_id}"
    output_path.mkdir(parents=True, exist_ok=True)
    
    register_custom_cmaps(FINAL_ROOM_CLASSES, FINAL_ICON_CLASSES)

    # --- Creación del Gráfico Comparativo ---
    fig, axes = plt.subplots(3, 3, figsize=(24, 24))
    fig.suptitle(f"Comparación para Muestra: '{sample_id}' | Checkpoint: {Path(checkpoint_path).name}", fontsize=24)

    # Fila 1: Segmentación de Habitaciones
    axes[0, 0].set_title('Entrada (Terreno)', fontsize=16); axes[0, 0].imshow(input_image_np, cmap='gray'); axes[0, 0].axis('off')
    axes[0, 1].set_title('GT Habitaciones', fontsize=16); im = axes[0, 1].imshow(gt_masks["room_seg_mask"], cmap='rooms', vmin=0, vmax=NUM_ROOM_CLASSES - 1); axes[0, 1].axis('off')
    axes[0, 2].set_title('Predicción Habitaciones', fontsize=16); im = axes[0, 2].imshow(pred_masks["room_seg_mask"], cmap='rooms', vmin=0, vmax=NUM_ROOM_CLASSES - 1); axes[0, 2].axis('off')
    
    # Fila 2: Segmentación de Iconos
    axes[1, 0].set_title('GT Iconos', fontsize=16); im = axes[1, 0].imshow(gt_masks["icon_seg_mask"], cmap='icons', vmin=0, vmax=NUM_ICON_CLASSES - 1); axes[1, 0].axis('off')
    axes[1, 1].set_title('Predicción Iconos', fontsize=16); im = axes[1, 1].imshow(pred_masks["icon_seg_mask"], cmap='icons', vmin=0, vmax=NUM_ICON_CLASSES - 1); axes[1, 1].axis('off')
    axes[1, 2].axis('off') # Celda vacía

    # Fila 3: Heatmaps de Juntas y Puntos Clave
    axes[2, 0].set_title('GT Juntas de Muro', fontsize=16); im = axes[2, 0].imshow(gt_masks["heatmaps"][0], cmap='hot'); axes[2, 0].axis('off')
    axes[2, 1].set_title('Predicción Juntas de Muro', fontsize=16); im = axes[2, 1].imshow(pred_masks["heatmaps"][0], cmap='hot'); axes[2, 1].axis('off')
    axes[2, 2].set_title('Predicción Centros de Icono', fontsize=16); im = axes[2, 2].imshow(pred_masks["heatmaps"][1], cmap='viridis'); axes[2, 2].axis('off')

    plt.tight_layout(rect=[0, 0.03, 1, 0.95])
    
    # Guardar la figura
    comparison_file = output_path / "comparison.png"
    plt.savefig(comparison_file)
    plt.close(fig) # Cerrar la figura para liberar memoria
    print(f" -> Visualización comparativa guardada en: {comparison_file}")

    # Guardar máscaras de predicción individuales
    cv2.imwrite(str(output_path / "pred_rooms.png"), pred_masks["room_seg_mask"].astype(np.uint8) * (255//NUM_ROOM_CLASSES))
    cv2.imwrite(str(output_path / "pred_icons.png"), pred_masks["icon_seg_mask"].astype(np.uint8) * (255//NUM_ICON_CLASSES))
    print(f" -> Máscaras de predicción individuales guardadas en: {output_path}")

    print("\n==============================================")
    print("=== INFERENCIA FINALIZADA EXITOSAMENTE ===")
    print("==============================================")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ejecuta inferencia y visualiza la salida de un modelo Plania entrenado.")
    parser.add_argument('--config', type=str, required=True, help='Ruta al archivo de configuración .yaml usado para el entrenamiento.')
    parser.add_argument('--checkpoint', type=str, required=True, help='Ruta al archivo de checkpoint del modelo (.pt).')
    parser.add_argument('--sample-id', type=str, required=True, help='ID (nombre de la carpeta) de la muestra en el conjunto de test a procesar.')
    parser.add_argument('--out-dir', type=str, default='inference_results', help='Directorio donde se guardarán los resultados.')
    
    args = parser.parse_args()
    
    run_inference(
        config_path=args.config,
        checkpoint_path=args.checkpoint,
        sample_id=args.sample_id,
        out_dir=args.out_dir
    )