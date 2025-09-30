// src/components/Dashboard.js
import React, { useEffect, useState } from 'react';
import api from '../utils/axiosConfig'; // Usa la instancia configurada de axios

const Dashboard = () => {
  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    const fetchProjects = async () => {
      try {
        const response = await api.get('projects/'); // Asume que tienes un endpoint para proyectos
        setProjects(response.data);
        setLoading(false);
      } catch (err) {
        console.error("Error al obtener proyectos:", err);
        setError("No se pudieron cargar los proyectos.");
        setLoading(false);
      }
    };
    fetchProjects();
  }, []);

  if (loading) return <p>Cargando proyectos...</p>;
  if (error) return <p style={{ color: 'red' }}>{error}</p>;

  return (
    <div>
      <h2>Dashboard (Ruta Protegida)</h2>
      <h3>Tus Proyectos:</h3>
      {projects.length > 0 ? (
        <ul>
          {projects.map((project) => (
            <li key={project.id}>{project.name}</li>
          ))}
        </ul>
      ) : (
        <p>No tienes proyectos aún.</p>
      )}
    </div>
  );
};

export default Dashboard;