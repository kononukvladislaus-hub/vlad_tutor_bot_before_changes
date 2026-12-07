import { Component } from 'react';
import { AlertTriangle } from 'lucide-react';

export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = {
      hasError: false,
      errorMessage: null,
    };
  }

  static getDerivedStateFromError(error) {
    return {
      hasError: true,
      errorMessage: error?.message || String(error),
    };
  }

  componentDidCatch(error, errorInfo) {
    console.error('[ErrorBoundary] WebApp render crashed:', error, errorInfo);
  }

  handleReload = () => {
    window.location.reload();
  };

  handleReset = () => {
    this.setState({ hasError: false, errorMessage: null });
  };

  render() {
    if (this.state.hasError) {
      return (
        <div className="app-shell flex min-h-screen items-center justify-center px-6 text-center">
          <div className="max-w-sm space-y-4">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl border border-amber-500/30 bg-amber-500/10">
              <AlertTriangle className="h-7 w-7 text-amber-300" />
            </div>
            <div className="space-y-2">
              <h1 className="text-xl font-semibold">Что-то пошло не так</h1>
              <p className="text-sm text-white/70">
                Приложение столкнулось с ошибкой и было остановлено, чтобы не зависнуть.
              </p>
              {this.state.errorMessage ? (
                <p className="break-words text-xs text-amber-200/80">{this.state.errorMessage}</p>
              ) : null}
            </div>
            <div className="grid gap-2">
              <button
                type="button"
                onClick={this.handleReload}
                className="w-full rounded-2xl bg-gradient-to-r from-amber-600 to-orange-600 px-4 py-3 text-sm font-semibold text-white"
              >
                Перезагрузить
              </button>
              <button
                type="button"
                onClick={this.handleReset}
                className="w-full rounded-2xl border border-white/10 bg-white/5 px-4 py-3 text-sm font-medium text-white/80"
              >
                Попробовать продолжить
              </button>
            </div>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
