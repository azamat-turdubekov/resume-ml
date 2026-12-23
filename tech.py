"""Технологии и программы, которые код узнаёт в тексте резюме.

Через «|» идут названия, после «=» другие написания через запятую. Чтобы добавить технологию, допишите её сюда.
"""
NAMES = """
Python=питон|Java|JavaScript=JS|TypeScript|C#|C++|C|Go=Golang|Rust|Ruby|PHP|Kotlin|Swift|Objective-C|Scala|Perl|Dart|R|Lua|Haskell|Elixir|Erlang|Clojure|Groovy|Delphi|Pascal|Fortran|COBOL|VBA|Visual Basic|MATLAB|Solidity|Julia|F#|Assembler=ассемблер|Bash|PowerShell|SQL|T-SQL|PL/SQL|PL/pgSQL|Clipper|FoxPro=Fox Pro,Visual FoxPro
HTML|HTML5|CSS|CSS3|SASS|SCSS|LESS|Stylus|XML|JSON|YAML|XSLT
React=React.js,ReactJS|React Native|Redux|Redux Toolkit|MobX|Vue.js=Vue,VueJS|Vuex|Pinia|Nuxt=Nuxt.js|Next.js=NextJS|Angular|AngularJS|Svelte|SvelteKit|Ember.js=Emberjs|Backbone.js|jQuery|jQuery UI|Bootstrap|Tailwind CSS=Tailwind|Material UI=MUI|Ant Design|Storybook|Webpack|Vite|Gulp|Grunt|Babel|ESLint|Prettier|npm|Yarn|pnpm|Three.js|D3.js|Chart.js|RxJS|AJAX|WebSocket=WebSockets|WebRTC|WebAssembly|Handlebars|Pug
Node.js=NodeJS,Node|Express=Express.js,ExpressJS|NestJS=Nest.js|Fastify|Koa|Deno|Django|Django REST Framework=DRF|Flask|FastAPI|Tornado|aiohttp|Celery|SQLAlchemy|Alembic|Pydantic|asyncio|Scrapy|BeautifulSoup=Beautiful Soup|CherryPy|Laravel|Symfony|Yii=Yii2|CodeIgniter|CakePHP|Zend Framework|Lumen|Phalcon|FuelPHP|Composer|Twig|Ruby on Rails=Rails|Sidekiq|Phoenix
Spring|Spring Framework|Spring Boot|Spring Security|Spring Cloud|Spring MVC|Spring Data|Hibernate|JPA|JDBC|JSP|JSF|Java EE|Jakarta EE|Java SE|JavaFX|Swing|Maven|Gradle|Tomcat|WildFly|JBoss|WebLogic|Lombok|Quarkus|Micronaut|Ktor|Vert.x|Netty|Stream API
.NET|.NET Core|.NET Framework|ASP.NET|ASP.NET Core|ASP.NET MVC|Entity Framework|Entity Framework Core=EF Core|Dapper|LINQ|WPF|WinForms=Windows Forms|WCF|Blazor|Xamarin|MAUI|SignalR|NuGet|Qt|Boost|STL|CMake|Crystal Reports
Android|Android SDK|Jetpack Compose|Jetpack|Retrofit|Room|Dagger|Hilt|Koin|Coroutines|iOS|SwiftUI|UIKit|Core Data|CocoaPods|Flutter|Ionic|Cordova|Expo|Firebase|OkHttp|RxJava|RxSwift
PostgreSQL=Postgres,постгрес|MySQL|MariaDB|SQLite|MS SQL=MSSQL|MS SQL Server=Microsoft SQL Server,SQL Server|Oracle|Oracle Database=Oracle DB|MongoDB|Redis|Memcached|Cassandra|ClickHouse|Elasticsearch=ElasticSearch,Elastic Search|OpenSearch|Solr|Sphinx|Neo4j|DynamoDB|CouchDB|Couchbase|InfluxDB|TimescaleDB|Greenplum|Vertica|Teradata|Snowflake|BigQuery|Redshift|Firebird|InterBase|DB2|MS Access=Microsoft Access|Supabase|NoSQL|Liquibase|Flyway|Prisma|Sequelize|TypeORM|Tarantool|YDB
Docker=докер|Docker Compose=docker-compose|Docker Swarm|Podman|Kubernetes=K8s,кубернетес|OpenShift|Helm|Istio|Rancher|Terraform|Terragrunt|Ansible|Puppet|Chef|SaltStack|Vagrant|Packer|Jenkins|TeamCity|GitLab CI|GitLab CI/CD|GitHub Actions|CircleCI|Travis CI|Bamboo|Argo CD=ArgoCD|Flux|CI/CD|DevOps|Prometheus|Grafana|Zabbix|Nagios|Loki|Jaeger|OpenTelemetry|Datadog|Sentry|New Relic|ELK=ELK Stack|Logstash|Kibana|Fluentd|Graylog|Vault|Consul|Nomad|Nexus|Artifactory|SonarQube|Splunk
Nginx|Apache|HAProxy|Traefik|Caddy|IIS|Varnish|Kafka|RabbitMQ|ActiveMQ|NATS|MQTT|ZeroMQ|gRPC|Protobuf|GraphQL|Apollo|REST|REST API=RESTful API,RESTful,REST-API|SOAP|OpenAPI|Swagger|OAuth=OAuth2,OAuth 2.0|JWT|LDAP|Active Directory|Keycloak
AWS|Amazon AWS|AWS Lambda|S3=AWS S3|EC2=AWS EC2|RDS|ECS|EKS|CloudFormation|CloudWatch|Azure|Azure DevOps|Google Cloud=GCP,Google Cloud Platform|Yandex Cloud=Яндекс Облако|DigitalOcean|Heroku|Vercel|Netlify|Cloudflare|OpenStack
Linux|Ubuntu|Debian|CentOS|Red Hat=RHEL|Fedora|Alpine|Arch Linux|FreeBSD|Astra Linux|Windows|Windows Server|macOS|Unix|VMware|VirtualBox|Hyper-V|Proxmox|KVM|Cisco|MikroTik|Juniper|TCP/IP|DNS|DHCP|VPN|OpenVPN|WireGuard|IPsec|VLAN|BGP|OSPF|Wireshark|pfSense|Asterisk|Kerberos|iptables|systemd|Veeam
Git=гит|GitHub=Git Hub|GitLab=Git Lab|Bitbucket|SVN=Subversion|Mercurial|Jira=джира|Confluence|Trello|Notion|YouTrack|Redmine|Asana|Slack|Miro|Scrum=скрам|Kanban=канбан|Agile|BPMN|UML|Visio|draw.io|PlantUML
OOP=ООП|SOLID|DDD|TDD|BDD|MVC|MVVM|CQRS|Microservices=микросервисы,микросервисов,микросервисах,микросервисами|Design Patterns
Selenium|Selenium WebDriver|Cypress|Playwright|Puppeteer|Postman|SoapUI|JMeter|Gatling|k6|Locust|Appium|JUnit|TestNG|Mockito|pytest|unittest|Jest|Mocha|Chai|Vitest|Testing Library|Cucumber|Allure|TestRail|Qase|Zephyr|TestLink|Charles|Fiddler|DevTools=Chrome DevTools|Burp Suite|Metasploit|Nmap|Kali Linux|OWASP
Pandas|NumPy|SciPy|scikit-learn=sklearn|TensorFlow|Keras|PyTorch|XGBoost|LightGBM|CatBoost|OpenCV|NLTK|spaCy|Hugging Face=HuggingFace|LangChain|YOLO|LLM|NLP|Computer Vision|Machine Learning=машинное обучение,машинного обучения|Deep Learning|Matplotlib|Seaborn|Plotly|Jupyter=Jupyter Notebook|MLflow|DVC|Kubeflow|Airflow|dbt|Spark|PySpark|Hadoop|Hive|Flink|Trino|Dask|NiFi|ETL|DWH|OLAP|Data Science|Big Data|Power BI|Power Query|Tableau|Looker|Superset|Metabase|QlikView|Qlik Sense|DataLens|SSRS|SSIS|Google Analytics|Google Tag Manager|Яндекс Метрика=Яндекс.Метрика|A/B
Figma=фигма|Sketch|Adobe XD|Photoshop=Photo Shop,фотошоп|Illustrator|InDesign|After Effects|Premiere Pro|Lightroom|DaVinci Resolve|CorelDRAW=Corel Draw|Blender|3ds Max|Cinema 4D|Zeplin|InVision|Axure|Tilda|Canva|Unity|Unreal Engine|Godot|OpenGL|Vulkan|WebGL|DirectX|AutoCAD|Revit|SolidWorks|ArchiCAD|Primavera P6
WordPress|WooCommerce|Drupal|Joomla|OpenCart|MODX|Magento|Shopify|Strapi|Битрикс=1С-Битрикс,1С-Bitrix,1С:Битрикс|Bitrix24=Битрикс24|amoCRM|Salesforce|SAP|ABAP|Odoo|Camunda|Контур.Экстерн
1С=1C|1С:Предприятие=1C:Предприятие|1С:Бухгалтерия=1C:Бухгалтерия|1С:Склад=1C:Склад|1С:ERP=1C:ERP|1С:УТ|1С:ЗУП|1С:Торговля
Office|Office 365|Excel=эксель|Word|PowerPoint=Power Point|Outlook|Access|MS Project=Microsoft Project|Google Sheets|Google Docs|G Suite|SharePoint
Eclipse|IntelliJ IDEA|PyCharm|WebStorm|PhpStorm|Visual Studio|Visual Studio Code=VS Code,VSCode|Android Studio|Xcode|Vim|Arduino|Raspberry Pi|STM32|ESP32|FreeRTOS|LabVIEW|PLC|SCADA|Blockchain|Ethereum|Web3|Web3.js|Hardhat|Telegram Bot API|aiogram|FFmpeg|Make
"""
# Обычные слова или части других названий: в рассказе об опыте засчитываем их только с точным регистром и в русской,
# казахской или кыргызской строке. «Set up actions to express steps» не значит Express
COMMON = set("""Go Rust Swift Spring Express Room Boost Word Access Office Make LESS Sketch Unity Composer Chef Puppet Vault Consul Nomad
Flask Bamboo Flux Phoenix Rails Oracle Apache Spark Hive Babel Yarn Prettier Dagger Hilt Koin Expo Swing Phalcon Lumen Node Sphinx Apollo
Notion Slack Charles Zephyr Allure Chai Mocha Jest Locust Windows REST Eclipse Excel Outlook Perl Ruby Dart Julia Scala Pascal Loki Nexus
Helm Alpine Fedora Snowflake SOLID STL Tilda Canva Blender Cucumber Solr Dask Trino Clipper Boost Grunt Gulp Vite Pug Agile A/B Lua""".split())
# Слишком короткие или общие: берём только из раздела навыков
SECTION_ONLY = {"XML", "JSON", "YAML", "C", "R", "Android", "iOS", "Office", "DevOps", "Data Science", "Big Data", "Windows", "A/B", "Make"}
