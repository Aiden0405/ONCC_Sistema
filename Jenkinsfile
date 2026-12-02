pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
    }

    stages {
        stage('Preparar entorno') {
            steps {
                script {
                    if (isUnix()) {
                        sh 'python3 -m venv .venv'
                        sh '.venv/bin/python -m pip install --upgrade pip'
                        sh '.venv/bin/python -m pip install -r requirements.txt'
                    } else {
                        bat 'python -m venv .venv'
                        bat '.venv\\Scripts\\python.exe -m pip install --upgrade pip'
                        bat '.venv\\Scripts\\python.exe -m pip install -r requirements.txt'
                    }
                }
            }
        }

        stage('Validar sintaxis') {
            steps {
                script {
                    if (isUnix()) {
                        sh '.venv/bin/python -m compileall -q app migrations tests'
                    } else {
                        bat '.venv\\Scripts\\python.exe -m compileall -q app migrations tests'
                    }
                }
            }
        }

        stage('Ejecutar pruebas') {
            steps {
                script {
                    if (isUnix()) {
                        sh 'mkdir -p reports'
                        sh '.venv/bin/python -m pytest tests -m "not database" -q --junitxml=reports/pytest.xml'
                    } else {
                        bat 'if not exist reports mkdir reports'
                        bat '.venv\\Scripts\\python.exe -m pytest tests -m "not database" -q --junitxml=reports/pytest.xml'
                    }
                }
            }
        }
    }

    post {
        always {
            junit testResults: 'reports/pytest.xml', allowEmptyResults: true
            archiveArtifacts artifacts: 'reports/pytest.xml', allowEmptyArchive: true
        }
    }
}
