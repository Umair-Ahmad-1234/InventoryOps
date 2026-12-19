pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '15'))
        timeout(time: 30, unit: 'MINUTES')
    }

    parameters {
        string(
            name: 'BACKEND_IMAGE_NAME',
            defaultValue: 'inventoryops-backend',
            description: 'Docker image repository name for the FastAPI backend'
        )
        string(
            name: 'FRONTEND_IMAGE_NAME',
            defaultValue: 'inventoryops-frontend',
            description: 'Docker image repository name for the React/Nginx frontend'
        )
        booleanParam(
            name: 'PUSH_LATEST_TAG',
            defaultValue: true,
            description: 'Also push the :latest tag alongside the versioned build-SHA tag on main'
        )
    }

    environment {
        DOCKERHUB_CREDENTIALS_ID = 'dockerhub-credentials'
        CI_NETWORK               = "inventoryops-ci-${env.BUILD_NUMBER}"
        CI_MONGO_CONTAINER       = "inventoryops-mongo-ci-${env.BUILD_NUMBER}"
        CI_MONGO_ALIAS           = 'mongo-ci'
        CI_TEST_DB               = 'inventoryops_pytest_db'
        BACKEND_TEST_IMAGE       = "inventoryops-backend-test:${env.BUILD_NUMBER}"
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                script {
                    env.GIT_COMMIT_SHORT = sh(
                        script: 'git rev-parse --short=7 HEAD',
                        returnStdout: true
                    ).trim()
                    env.IMAGE_TAG = "${env.BUILD_NUMBER}-${env.GIT_COMMIT_SHORT}"
                    env.RESOLVED_BRANCH = env.BRANCH_NAME ?: (env.GIT_BRANCH ?: '').replaceFirst('^origin/', '')
                    echo "Building InventoryOps | Branch: ${env.RESOLVED_BRANCH} | Commit: ${env.GIT_COMMIT_SHORT} | Tag: ${env.IMAGE_TAG}"
                }
            }
        }

        stage('Backend Dependencies') {
            steps {
                sh '''
                    set -euo pipefail
                    docker build -t "${BACKEND_TEST_IMAGE}" -f - ./backend <<'EOF'
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY pytest.ini ./
COPY app ./app
COPY tests ./tests
EOF
                '''
            }
        }

        stage('Backend Tests') {
            steps {
                sh '''
                    set -euo pipefail
                    docker network create "${CI_NETWORK}"

                    docker run -d \
                        --name "${CI_MONGO_CONTAINER}" \
                        --network "${CI_NETWORK}" \
                        --network-alias "${CI_MONGO_ALIAS}" \
                        mongo:7 \
                        mongod --bind_ip_all --replSet rs0

                    echo "Waiting for CI MongoDB container..."
                    until docker exec "${CI_MONGO_CONTAINER}" mongosh --quiet --eval "db.adminCommand('ping').ok" 2>/dev/null | grep -q 1; do
                        sleep 2
                    done

                    echo "Initializing CI MongoDB replica set (rs0)..."
                    docker exec "${CI_MONGO_CONTAINER}" mongosh --quiet --eval '
                        try {
                            rs.status();
                            print("Replica set already initialized");
                        } catch (e) {
                            const res = rs.initiate({
                                _id: "rs0",
                                members: [{ _id: 0, host: "mongo-ci:27017" }]
                            });
                            if (!res || res.ok !== 1) {
                                throw new Error("Replica set initiate failed: " + JSON.stringify(res));
                            }
                        }
                    '

                    echo "Waiting for CI MongoDB primary..."
                    until docker exec "${CI_MONGO_CONTAINER}" mongosh --quiet --eval "db.hello().isWritablePrimary" 2>/dev/null | grep -q true; do
                        sleep 2
                    done

                    echo "Verifying replica set readiness and running pytest (zero skipped tests allowed)..."
                    docker run --rm \
                        --network "${CI_NETWORK}" \
                        -e MONGO_URI="mongodb://${CI_MONGO_ALIAS}:27017/${CI_TEST_DB}?replicaSet=rs0" \
                        -e MONGO_DB_NAME="${CI_TEST_DB}" \
                        "${BACKEND_TEST_IMAGE}" \
                        bash -lc '
                            set -euo pipefail
                            python -c "import os, pymongo; h = pymongo.MongoClient(os.environ[\"MONGO_URI\"], serverSelectionTimeoutMS=5000).admin.command(\"hello\"); assert h.get(\"setName\") == \"rs0\" and h.get(\"isWritablePrimary\") is True, f\"Replica set not ready: {h}\"; print(\"Verified rs0 primary:\", h.get(\"setName\"))"
                            pytest -v -rs
                        '
                '''
            }
        }

        stage('Frontend Dependencies') {
            steps {
                sh '''
                    set -euo pipefail
                    if command -v npm >/dev/null 2>&1; then
                        cd frontend
                        npm ci
                    else
                        echo "Host npm not found; verifying reproducible npm ci inside node:20-alpine container..."
                        docker build -t "inventoryops-frontend-ci:${IMAGE_TAG}" -f - ./frontend <<'EOF'
FROM node:20-alpine
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
EOF
                    fi
                '''
            }
        }

        stage('Frontend Build') {
            steps {
                sh '''
                    set -euo pipefail
                    if command -v npm >/dev/null 2>&1; then
                        cd frontend
                        npm run build
                    else
                        docker run --rm "inventoryops-frontend-ci:${IMAGE_TAG}" npm run build
                    fi
                '''
            }
        }

        stage('Docker Image Build') {
            steps {
                sh '''
                    set -euo pipefail
                    docker build \
                        -t "${BACKEND_IMAGE_NAME}:${IMAGE_TAG}" \
                        -t "${BACKEND_IMAGE_NAME}:latest" \
                        ./backend

                    docker build \
                        -t "${FRONTEND_IMAGE_NAME}:${IMAGE_TAG}" \
                        -t "${FRONTEND_IMAGE_NAME}:latest" \
                        ./frontend
                '''
            }
        }

        stage('Docker Hub Push') {
            when {
                expression {
                    return env.RESOLVED_BRANCH == 'main'
                }
            }
            steps {
                script {
                    try {
                        withCredentials([usernamePassword(
                            credentialsId: env.DOCKERHUB_CREDENTIALS_ID,
                            usernameVariable: 'DOCKERHUB_USER',
                            passwordVariable: 'DOCKERHUB_TOKEN'
                        )]) {
                            try {
                                sh '''
                                    set -euo pipefail
                                    echo "${DOCKERHUB_TOKEN}" | docker login -u "${DOCKERHUB_USER}" --password-stdin

                                    BACKEND_REMOTE="${DOCKERHUB_USER}/${BACKEND_IMAGE_NAME}"
                                    FRONTEND_REMOTE="${DOCKERHUB_USER}/${FRONTEND_IMAGE_NAME}"

                                    docker tag "${BACKEND_IMAGE_NAME}:${IMAGE_TAG}" "${BACKEND_REMOTE}:${IMAGE_TAG}"
                                    docker tag "${FRONTEND_IMAGE_NAME}:${IMAGE_TAG}" "${FRONTEND_REMOTE}:${IMAGE_TAG}"

                                    docker push "${BACKEND_REMOTE}:${IMAGE_TAG}"
                                    docker push "${FRONTEND_REMOTE}:${IMAGE_TAG}"

                                    if [ "${PUSH_LATEST_TAG}" = "true" ]; then
                                        docker tag "${BACKEND_IMAGE_NAME}:${IMAGE_TAG}" "${BACKEND_REMOTE}:latest"
                                        docker tag "${FRONTEND_IMAGE_NAME}:${IMAGE_TAG}" "${FRONTEND_REMOTE}:latest"
                                        docker push "${BACKEND_REMOTE}:latest"
                                        docker push "${FRONTEND_REMOTE}:latest"
                                    fi
                                '''
                            } finally {
                                sh 'docker logout || true'
                            }
                        }
                    } catch (org.jenkinsci.plugins.credentialsbinding.impl.CredentialNotFoundException e) {
                        echo "Skipping Docker Hub push: Jenkins credential '${env.DOCKERHUB_CREDENTIALS_ID}' is not configured yet."
                    }
                }
            }
        }
    }

    post {
        always {
            sh '''
                docker rm -f "${CI_MONGO_CONTAINER}" >/dev/null 2>&1 || true
                docker network rm "${CI_NETWORK}" >/dev/null 2>&1 || true
                docker rmi -f "${BACKEND_TEST_IMAGE}" >/dev/null 2>&1 || true
                docker rmi -f "inventoryops-frontend-ci:${IMAGE_TAG:-none}" >/dev/null 2>&1 || true
            '''
        }
        success {
            echo "InventoryOps CI/CD pipeline succeeded for tag ${env.IMAGE_TAG ?: env.BUILD_NUMBER}."
        }
        failure {
            echo "InventoryOps CI/CD pipeline failed. Review the failing stage logs above."
        }
    }
}
