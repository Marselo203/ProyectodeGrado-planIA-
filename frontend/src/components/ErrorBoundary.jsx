import { Component } from "react"
import ErrorPage from "./ErrorPage"

// Captura cualquier error de renderizado en el árbol de React y muestra
// una página de error amigable en lugar de una pantalla en blanco.
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false, error: null }
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error }
  }

  componentDidCatch(error, info) {
    // Log para depuración (en producción podría enviarse a un servicio externo)
    console.error("ErrorBoundary capturó un error:", error, info)
  }

  handleReset = () => {
    this.setState({ hasError: false, error: null })
    window.location.href = "/"
  }

  handleReload = () => {
    window.location.reload()
  }

  render() {
    if (this.state.hasError) {
      return (
        <ErrorPage
          code="500"
          title="Ocurrió un error inesperado"
          message="Algo falló en la aplicación. Puedes recargar la página o volver al inicio. Si el problema persiste, inténtalo más tarde."
          primaryLabel="Recargar página"
          onPrimary={this.handleReload}
          secondaryLabel="Volver al inicio"
          onSecondary={this.handleReset}
          logo={this.props.logo}
        />
      )
    }
    return this.props.children
  }
}
