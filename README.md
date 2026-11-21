\# NOESIS – Semantic Data Intelligence Platform



\*\*A Data Engineering, Knowledge Graph and Semantic Analytics Project using the LifeSnaps Dataset\*\*



\## 1. Project Overview



NOESIS is a data intelligence platform designed to transform wearable-device activity data into structured, validated, semantically enriched and queryable information.



The project combines data engineering, ontology engineering, RDF knowledge representation, graph databases and interactive analytics.



The platform aims to:

\- Build a reliable data processing pipeline.

\- Improve data quality through validation and duplicate detection.

\- Represent activity data using semantic web standards.

\- Build a knowledge graph to connect participants, activities and observations.

\- Enable semantic analytics using SPARQL.

\- Provide an interactive dashboard for data exploration and demonstration.



\## 2. Dataset – LifeSnaps



NOESIS uses the LifeSnaps dataset, containing daily and hourly activity measurements.



\*\*Dataset summary\*\*



| Metric | Value |

|---|---:|

| Original participants | 71 |

| Daily activity records | 7,410 |

| Hourly activity records | 159,438 |

| Daily data period | 8 April 2021 – 22 January 2022 |

| Daily analytics columns | 13 |

| Hourly analytics columns | 10 |



The dataset includes measurements such as:

\- Steps

\- Calories

\- Distance

\- Heart rate

\- Sleep duration

\- Sleep efficiency

\- Stress score

\- Activity timestamps



Missing values are preserved rather than automatically replaced with zero.



\## 3. Data Engineering – Bronze, Silver and Gold Architecture



NOESIS implements a multi-layer data engineering architecture.



\### Bronze Layer

\- Ingests the original daily and hourly datasets.

\- Preserves the source data.

\- Stores the ingested data in Parquet format.



\### Silver Layer

\- Validates data quality.

\- Investigates duplicate records.

\- Removes exact duplicates.

\- Preserves conflicting records for review.

\- Maintains data quality flags.



\### Gold Layer

\- Produces analytics-ready datasets.

\- Standardises the daily and hourly records.

\- Provides cleaned data for RDF conversion, analytics and knowledge graph integration.



\*\*Main ETL scripts\*\*



1\. `01\_inspect\_lifesnaps.py`

2\. `02\_create\_bronze.py`

3\. `03\_validate\_data.py`

4\. `04\_investigate\_duplicates.py`

5\. `05\_create\_silver.py`

6\. `06\_verify\_silver.py`

7\. `07\_create\_gold.py`

8\. `08\_verify\_gold.py`



\## 4. Semantic Web and Ontology Engineering



NOESIS uses an OWL ontology to represent the structure and relationships of the LifeSnaps data.



\*\*Core ontology:\*\* `ontology/core/NOESIS.rdf`



The ontology uses established semantic web vocabularies:



\- OWL – Ontology modelling

\- RDF – Resource Description Framework

\- SOSA – Sensor, Observation, Sample, and Actuator ontology

\- SSN – Semantic Sensor Network ontology

\- PROV-O – Provenance ontology

\- OWL-Time – Temporal representation



The ontology models concepts such as:

\- Participant

\- Dataset

\- DailyActivity

\- HourlyActivity

\- Measurement

\- SleepRecord

\- StepCount

\- DataProcessingActivity

\- TimeRecord



It also defines object properties and data properties to represent relationships and measurements.



\## 5. RDF Knowledge Graph



The project converts cleaned LifeSnaps data into RDF using RDFLib.



The full RDF export contains:



| Metric | Result |

|---|---:|

| Total RDF triples | 5,676,880 |

| SOSA observations | 465,429 |

| Participants | 71 |

| Daily activities converted | 7,410 |

| Hourly activities converted | 159,438 |

| Daily temporal intervals | 283 |



The RDF model connects:

\- Participants with their daily and hourly activities.

\- Activities with their observations.

\- Observations with measured properties and results.

\- Observations with temporal information.

\- Processing activities with source and generated datasets through provenance relationships.



The project also uses PROV-O to describe the data processing activity and the origin of generated RDF data.



\*\*Main scripts:\*\*

\- `scripts/convert\_lifesnaps\_to\_rdf.py`

\- `scripts/convert\_lifesnaps\_to\_rdf\_sosa\_prov\_time.py`



\## 6. Neo4j Knowledge Graph



NOESIS integrates Neo4j to provide graph-based exploration of participants and their activities.



The graph includes the following node labels:

\- Participant

\- DailyActivity

\- HourlyActivity

\- Date



Main relationships:



\- `HAS\_DAILY\_ACTIVITY`

\- `HAS\_HOURLY\_ACTIVITY`

\- `RECORDED\_ON`



Neo4j enables users to explore participant activity records, identify relationships and visualise connected data.



\*\*Main integration scripts:\*\*

\- `scripts/import\_lifesnaps\_to\_neo4j.py`

\- `scripts/sync\_lifesnaps\_to\_neo4j.py`



\## 7. SPARQL Analytics



SPARQL is used to query the RDF knowledge graph and retrieve semantic information.



The project includes analytical queries for:

\- Counting participants.

\- Counting daily and hourly activities.

\- Retrieving observations for selected participants.

\- Exploring temporal entities.

\- Examining data provenance.

\- Ranking participants by average daily steps.

\- Analysing average calories, distance, resting heart rate and sleep duration.

\- Identifying participants with the highest number of activity days.



Missing measurements are excluded from relevant averages rather than treated as zero.



\*\*Main query scripts:\*\*

\- `scripts/run\_noesis\_sparql.py`

\- `scripts/run\_advanced\_sparql\_v2.py`



Query definitions are maintained in the `queries/` directory where available.



\## 8. Streamlit Dashboard



NOESIS includes a Streamlit application for interactive data exploration and project demonstration.



The application provides functionality for:

\- Adding demonstration data.

\- Viewing activity records.

\- Exploring the data pipeline.

\- Visualising the Neo4j knowledge graph.

\- Exploring the ontology.

\- Managing demonstration records.



The dashboard connects the data engineering and semantic components through an interactive interface.



\## 9. Technology Stack



| Category | Technologies |

|---|---|

| Programming | Python |

| Data Processing | Pandas, PyArrow |

| Data Storage | Parquet |

| Data Engineering | Bronze, Silver and Gold architecture |

| Semantic Web | RDF, OWL, SOSA, SSN, PROV-O |

| RDF Processing | RDFLib |

| Ontology Development | Protégé |

| Graph Database | Neo4j |

| Query Language | SPARQL, Cypher |

| Dashboard | Streamlit |

| API | FastAPI |

| Workflow Orchestration | Apache Airflow |

| Version Control | Git, GitHub |



\## 10. Project Structure



```text

NOESIS/

│

├── airflow/

│   └── dags/

│

├── api/

│   └── main.py

│

├── docs/

│   ├── data\_profile/

│   └── data\_quality/

│

├── lib/

│

├── ontology/

│   └── core/

│       └── NOESIS.rdf

│

├── scripts/

│   ├── 01\_inspect\_lifesnaps.py

│   ├── 02\_create\_bronze.py

│   ├── 03\_validate\_data.py

│   ├── 04\_investigate\_duplicates.py

│   ├── 05\_create\_silver.py

│   ├── 06\_verify\_silver.py

│   ├── 07\_create\_gold.py

│   ├── 08\_verify\_gold.py

│   ├── import\_lifesnaps\_to\_neo4j.py

│   └── sync\_lifesnaps\_to\_neo4j.py

│

├── app.py

├── rdf\_kg.py

├── rdf\_tab.py

├── requirements.txt

├── requirements\_rdf\_click.txt

├── README.md

└── .gitignore

```



\## 11. Installation and Configuration



\### Prerequisites



\- Python

\- Git

\- Neo4j Desktop (for graph database functionality)



\### Clone the repository



```bash

git clone https://github.com/YOUR\_USERNAME/NOESIS-LifeSnaps-Project.git

cd NOESIS-LifeSnaps-Project

```



\### Create a virtual environment



Windows PowerShell:



```powershell

python -m venv .venv

.venv\\Scripts\\Activate.ps1

```



\### Install dependencies



```powershell

pip install -r requirements.txt

```



\### Configure Neo4j



Set the connection details through environment variables. Never store database passwords in source code.



```powershell

$env:NEO4J\_URI = "bolt://127.0.0.1:7687"

$env:NEO4J\_USER = "neo4j"

$env:NEO4J\_PASSWORD = Read-Host "Enter Neo4j password"

```



\### Run the Streamlit application



```powershell

streamlit run app.py

```



\### Run the data pipeline



Execute the scripts in sequence after placing the required source datasets in the expected input locations:



```powershell

python scripts/01\_inspect\_lifesnaps.py

python scripts/02\_create\_bronze.py

python scripts/03\_validate\_data.py

python scripts/04\_investigate\_duplicates.py

python scripts/05\_create\_silver.py

python scripts/06\_verify\_silver.py

python scripts/07\_create\_gold.py

python scripts/08\_verify\_gold.py

```



\*\*Note:\*\* The original LifeSnaps dataset and generated Parquet/RDF exports are not included in the GitHub repository. Configure the expected input paths before running the pipeline.



\## 12. Future Improvements



Potential future development includes:

\- More automated data ingestion and synchronisation.

\- Expanded ontology-based reasoning.

\- Advanced semantic analytics.

\- Improved dashboard visualisations.

\- Automated data quality monitoring.

\- Further integration of API and workflow orchestration components.



\## 13. Conclusion



NOESIS demonstrates how data engineering and semantic technologies can work together to transform wearable activity data into structured, validated and interconnected knowledge.



By combining a multi-layer ETL pipeline, OWL ontology, RDF, SOSA observations, PROV-O provenance, Neo4j and SPARQL, the project provides a foundation for semantic data intelligence and graph-based analytics.



\---



\*\*Project:\*\* NOESIS – Semantic Data Intelligence Platform  

\*\*Dataset:\*\* LifeSnaps  

\*\*Academic Context:\*\* Master’s in Data Intelligence  

\*\*Repository:\*\* NOESIS-LifeSnaps-Project



