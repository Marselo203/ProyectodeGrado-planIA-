import { useNavigate } from "react-router-dom"
import ErrorPage from "./ErrorPage"

// Página 404: ruta/URL no encontrada.
export default function NotFound({ logo }) {
  const navigate = useNavigate()
  return (
    <ErrorPage
      code="404"
      title="Página no encontrada"
      message="La página que buscas no existe o el enlace es incorrecto. Verifica la dirección o vuelve al inicio."
      primaryLabel="Volver al inicio"
      onPrimary={() => navigate("/")}
      logo={logo}
    />
  )
}
