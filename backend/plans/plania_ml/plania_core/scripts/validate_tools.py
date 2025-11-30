import os, argparse, pandas as pd, matplotlib.pyplot as plt

def load_csv(p, name):
    df = pd.read_csv(p)
    df = df[['y','x','class']].copy()
    df['y'] = pd.to_numeric(df['y'], errors='coerce')
    df['x'] = pd.to_numeric(df['x'], errors='coerce')
    df['class'] = pd.to_numeric(df['class'], errors='coerce').astype('Int64')
    df['source'] = name
    df = df.dropna()
    return df

def center_points_together(dfs, width, height, method="bbox"):
    """
    Calcula un único (dx, dy) usando todos los puntos y centra el conjunto
    en el centro de la imagen. method: 'bbox' (centro del encuadre) o 'centroid' (media).
    """
    combo = pd.concat([d[['x','y']] for d in dfs], ignore_index=True)

    if method == "centroid":
        cx = combo['x'].mean()
        cy = combo['y'].mean()
    else:  # 'bbox'
        x_min, x_max = combo['x'].min(), combo['x'].max()
        y_min, y_max = combo['y'].min(), combo['y'].max()
        cx = (x_min + x_max) / 2.0
        cy = (y_min + y_max) / 2.0

    # Centro de la imagen
    img_cx, img_cy = width / 2.0, height / 2.0
    dx, dy = img_cx - cx, img_cy - cy

    # Aplica desplazamiento y recorta
    for d in dfs:
        d['x'] = (d['x'] + dx).clip(0, width)
        d['y'] = (d['y'] + dy).clip(0, height)

    return dx, dy

def main(icons_p, junctions_p, openings_p, width, height, outdir):
    os.makedirs(outdir, exist_ok=True)

    icons = load_csv(icons_p, 'icons')
    juncs = load_csv(junctions_p, 'junctions')
    opens = load_csv(openings_p, 'openings')

    # ---- Centrar todos los puntos en el medio de la imagen ----
    dx, dy = center_points_together([icons, juncs, opens], width, height, method="bbox")
    print(f"[center] desplazamiento aplicado: dx={dx:.3f}, dy={dy:.3f}")

    def report(df, W, H):
        oob = df[(df.x<0)|(df.x>W)|(df.y<0)|(df.y>H)]
        print(f"{df.source.iloc[0]}: {len(df)} puntos | dup: {df.duplicated(['y','x','class']).sum()} | oob: {len(oob)}")
        print("  clases:", sorted(df['class'].dropna().unique().tolist()))

    print("== Resumen (ya centrados) ==")
    for d in (icons, juncs, opens):
        report(d, width, height)

    def save_scatter(df, fname):
        fig = plt.figure(figsize=(6,7))
        ax = plt.gca()
        ax.scatter(df['x'], df['y'], s=10)
        ax.set_xlim(0, width); ax.set_ylim(height, 0)  # invertir Y (coordenadas de imagen)
        ax.set_title(f"{df.source.iloc[0]} ({len(df)} pts) — centered")
        ax.set_xlabel("x"); ax.set_ylabel("y")
        fig.tight_layout(); fig.savefig(f"{outdir}/{fname}", dpi=150); plt.close(fig)

    save_scatter(icons, "icons_scatter_centered.png")
    save_scatter(juncs, "junctions_scatter_centered.png")
    save_scatter(opens, "openings_scatter_centered.png")

    # Guardar deduplicados (ya centrados)
    for d in (icons, juncs, opens):
        d.drop_duplicates(['y','x','class']).to_csv(f"{outdir}/{d.source.iloc[0]}_dedup_centered.csv", index=False)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--icons", required=True)
    ap.add_argument("--junctions", required=True)
    ap.add_argument("--openings", required=True)
    ap.add_argument("--width", type=float, required=True)
    ap.add_argument("--height", type=float, required=True)
    ap.add_argument("--outdir", default="out")
    args = ap.parse_args()
    main(args.icons, args.junctions, args.openings, args.width, args.height, args.outdir)
