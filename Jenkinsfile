pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '20'))
    }

    environment {
        REGISTRY          = 'ghcr.io'
        GH_OWNER          = 'tarunsri1983'
        APP_REPO_URL      = 'https://github.com/tarunsri1983/python-cicd-demo.git'
        MANIFEST_REPO_URL = 'https://github.com/tarunsri1983/k8s-manifests.git'
        IMAGE_NAME        = 'python-service'
        HELM_CHART_DIR    = 'charts/python-service'
        K8S_NAMESPACE     = 'apps-prod'
        RELEASE_NAME      = 'python-service'

        GIT_CREDS_ID      = 'github-pat-creds'
        GHCR_CREDS_ID     = 'ghcr-creds'
        SONAR_ENV_NAME    = 'SonarQube'
        KUBECONFIG_ID     = 'k8s-kubeconfig'
    }

    stages {
        stage('Checkout App') {
            steps {
                dir('app') {
                    checkout([
                        $class: 'GitSCM',
                        branches: [[name: '*/main']],
                        userRemoteConfigs: [[
                            url: "${APP_REPO_URL}",
                            credentialsId: "${GIT_CREDS_ID}"
                        ]]
                    ])
                    script {
                        env.GIT_SHA = sh(script: 'git rev-parse --short HEAD', returnStdout: true).trim()
                        env.IMAGE_TAG = "${env.GIT_SHA}-${BUILD_NUMBER}"
                        env.FULL_IMAGE = "${REGISTRY}/${GH_OWNER}/${IMAGE_NAME}:${IMAGE_TAG}"
                    }
                }
            }
        }

        stage('Build & Test Python') {
            steps {
                dir('app') {
                    sh '''
                        python3 -m venv .venv
                        . .venv/bin/activate
                        python -m pip install --upgrade pip
                        pip install -r requirements.txt
                        if [ -f requirements-dev.txt ]; then pip install -r requirements-dev.txt; fi
                        pytest --junitxml=reports/junit.xml --cov=app --cov-report=xml:reports/coverage.xml
                    '''
                }
            }
            post {
                always {
                    junit testResults: 'app/reports/junit.xml', allowEmptyResults: true
                }
            }
        }

        stage('SonarQube Analysis') {
            steps {
                dir('app') {
                    withSonarQubeEnv("${SONAR_ENV_NAME}") {
                        sh '''
                            sonar-scanner \
                              -Dsonar.projectKey=${GH_OWNER}_${IMAGE_NAME} \
                              -Dsonar.sources=. \
                              -Dsonar.exclusions=**/.venv/**,**/tests/** \
                              -Dsonar.python.coverage.reportPaths=reports/coverage.xml
                        '''
                    }
                }
            }
        }

        stage('Quality Gate') {
            steps {
                timeout(time: 5, unit: 'MINUTES') {
                    waitForQualityGate abortPipeline: true
                }
            }
        }

        stage('Build Docker Image') {
            steps {
                dir('app') {
                    sh '''
                        docker build \
                          --build-arg BUILD_NUMBER=${BUILD_NUMBER} \
                          --build-arg GIT_SHA=${GIT_SHA} \
                          -t "${FULL_IMAGE}" \
                          -t "${REGISTRY}/${GH_OWNER}/${IMAGE_NAME}:latest" \
                          .
                    '''
                }
            }
        }

        stage('Trivy Image Scan') {
            steps {
                sh '''
                    trivy image \
                      --exit-code 1 \
                      --severity HIGH,CRITICAL \
                      --ignore-unfixed \
                      --format table \
                      "${FULL_IMAGE}"

                    trivy image \
                      --format json \
                      --output trivy-report.json \
                      "${FULL_IMAGE}"
                '''
            }
            post {
                always {
                    archiveArtifacts artifacts: 'trivy-report.json', allowEmptyArchive: true
                }
            }
        }

        stage('Push Image to GHCR') {
            steps {
                withCredentials([usernamePassword(
                    credentialsId: "${GHCR_CREDS_ID}",
                    usernameVariable: 'GHCR_USER',
                    passwordVariable: 'GHCR_TOKEN'
                )]) {
                    sh '''
                        echo "${GHCR_TOKEN}" | docker login "${REGISTRY}" -u "${GHCR_USER}" --password-stdin
                        docker push "${FULL_IMAGE}"
                        docker push "${REGISTRY}/${GH_OWNER}/${IMAGE_NAME}:latest"
                    '''
                }
            }
        }

        stage('Hydrate K8s Manifests') {
            steps {
                dir('manifests') {
                    checkout([
                        $class: 'GitSCM',
                        branches: [[name: '*/main']],
                        userRemoteConfigs: [[
                            url: "${MANIFEST_REPO_URL}",
                            credentialsId: "${GIT_CREDS_ID}"
                        ]]
                    ])
                    withCredentials([usernamePassword(
                        credentialsId: "${GHCR_CREDS_ID}",
                        usernameVariable: 'GIT_USER',
                        passwordVariable: 'GIT_PASS'
                    )]) {
                        sh '''
                            git config user.name "jenkins-bot"
                            git config user.email "jenkins-bot@example.com"

                            if [ -f deploy.yaml ]; then
                                yq -i ".spec.template.spec.containers[0].image = \"${FULL_IMAGE}\"" deploy.yaml
                            fi

                            if [ -f values-prod.yaml ]; then
                                yq -i ".image.repository = \"${REGISTRY}/${GH_OWNER}/${IMAGE_NAME}\"" values-prod.yaml
                                yq -i ".image.tag = \"${IMAGE_TAG}\"" values-prod.yaml
                            fi

                            if ! git diff --quiet; then
                                git add -A
                                git commit -m "chore(release): hydrate ${IMAGE_NAME} to ${IMAGE_TAG}"
                                git push "https://${GIT_USER}:${GIT_PASS}@github.com/${GH_OWNER}/k8s-manifests.git" HEAD:main
                            else
                                echo "No manifest changes to commit."
                            fi
                        '''
                    }
                }
            }
        }

        stage('Package Helm Chart') {
            steps {
                sh '''
                    mkdir -p artifacts/helm
                    helm lint "${HELM_CHART_DIR}"
                    helm package "${HELM_CHART_DIR}" \
                      --app-version "${GIT_SHA}" \
                      --version "0.1.${BUILD_NUMBER}" \
                      --destination artifacts/helm
                '''
            }
            post {
                success {
                    archiveArtifacts artifacts: 'artifacts/helm/*.tgz', fingerprint: true
                }
            }
        }

        stage('Deploy to Kubernetes') {
            steps {
                withCredentials([file(credentialsId: "${KUBECONFIG_ID}", variable: 'KUBECONFIG')]) {
                    sh '''
                        VALUES_FLAG=""
                        if [ -f manifests/values-prod.yaml ]; then
                            VALUES_FLAG="-f manifests/values-prod.yaml"
                        fi

                        helm upgrade --install "${RELEASE_NAME}" \
                          artifacts/helm/${IMAGE_NAME}-0.1.${BUILD_NUMBER}.tgz \
                          --namespace "${K8S_NAMESPACE}" \
                          --create-namespace \
                          ${VALUES_FLAG} \
                          --set image.repository="${REGISTRY}/${GH_OWNER}/${IMAGE_NAME}" \
                          --set image.tag="${IMAGE_TAG}" \
                          --atomic \
                          --wait \
                          --timeout 5m

                        kubectl rollout status "deployment/${RELEASE_NAME}" -n "${K8S_NAMESPACE}" --timeout=3m
                    '''
                }
            }
        }
    }

    post {
        always {
            sh 'docker logout "${REGISTRY}" || true'
            cleanWs(deleteDirs: true, notFailBuild: true)
        }
    }
}
