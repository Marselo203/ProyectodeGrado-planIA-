// frontend/src/pages/ComponentPalette.jsx
import React from 'react';

const categories = [
  {
    title: '🧱 Estructura',
    items: [
      { type: 'door', label: '🚪 Puerta', desc: 'Abertura con arco de apertura', default: { w: 90, h: 45, swing: 90, type: 'door' } },
      { type: 'window', label: '🪟 Ventana', desc: 'Abertura acristalada en pared', default: { w: 120, h: 10, type: 'window' } },
      { type: 'stairs', label: '🪜 Escalera', desc: 'Tramo de escalera (categoría del modelo)', default: { type: 'stairs' } },
    ],
  },
];

export default function ComponentPalette({ onAddComponent }) {
  const handleAddComponent = (component) => {
    if (component.type === 'stairs') {
      onAddComponent('stairs', {});
    } else {
      onAddComponent('opening', { ...component.default });
    }
  };

  return (
    <aside className="component-palette">
      <h4>🧱 Componentes</h4>

      {categories.map((cat) => (
        <div key={cat.title} className="palette-category">
          <div className="palette-category-title">{cat.title}</div>
          <div className="component-list">
            {cat.items.map((comp) => (
              <button
                key={comp.type}
                className="btn component-item"
                onClick={() => handleAddComponent(comp)}
                title={comp.desc}
              >
                {comp.label}
              </button>
            ))}
          </div>
        </div>
      ))}

      <p className="palette-hint">
        💡 Haz clic en un componente para añadirlo al centro del plano. Luego arrástralo para posicionarlo.
      </p>
    </aside>
  );
}