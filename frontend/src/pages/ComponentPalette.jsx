// frontend/src/pages/ComponentPalette.jsx
import React from 'react';

const components = [
  { type: 'door', label: '🚪 Puerta', default: { w: 90, h: 45, swing: 90, type: 'door' } },
  { type: 'window', label: '🪟 Ventana', default: { w: 120, h: 10, type: 'window' } },
  { type: 'bed', label: '🛏️ Cama', default: { w: 160, h: 200, kind: 'bed' } },
  { type: 'sofa', label: '🛋️ Sofá', default: { w: 200, h: 90, kind: 'sofa' } },
  { type: 'table', label: '🪑 Mesa', default: { w: 150, h: 80, kind: 'table' } },
  { type: 'wc', label: '🚽 Inodoro', default: { w: 40, h: 65, kind: 'wc' } },
  { type: 'sink', label: '⚪ Lavabo', default: { w: 50, h: 40, kind: 'sink' } },
  { type: 'shower', label: '🚿 Ducha', default: { w: 100, h: 100, kind: 'shower' } },
];

export default function ComponentPalette({ onAddComponent }) {
  const handleAddComponent = (component) => {
    if (['door', 'window'].includes(component.type)) {
      onAddComponent('opening', { ...component.default });
    } else {
      onAddComponent('furn', { ...component.default });
    }
  };

  return (
    <aside className="component-palette">
      <h4>🧱 Componentes</h4>
      <div className="component-list">
        {components.map((comp) => (
          <button 
            key={comp.type} 
            className="btn component-item" 
            onClick={() => handleAddComponent(comp)}
            style={{
              width: '100%',
              textAlign: 'left',
              backgroundColor: '#fff',
              border: '1px solid #ddd',
              padding: '8px',
              marginBottom: '8px',
              cursor: 'pointer'
            }}
          >
            {comp.label}
          </button>
        ))}
      </div>
      <p style={{ fontSize: '12px', color: '#666', marginTop: '10px' }}>
        Haz clic en un componente para añadirlo al centro del plano.
      </p>
    </aside>
  );
}