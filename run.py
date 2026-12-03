from app import create_app

# Llamamos a la función que crea la aplicación con todas sus configuraciones
app = create_app()

if __name__ == '__main__':
    app.run(debug=app.config.get('APP_ENV') in {'development', 'dev'}, port=5000)