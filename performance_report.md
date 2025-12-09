# Performance Report

## Experimental Design

To measure the performance of the Model Registry under load, we designed an experiment that simulates a realistic high-concurrency scenario.

### Setup
-   **Registry Content**: The registry is populated with **500 distinct model artifacts**.
    -   1 "Real" model: `Tiny-LLM` (ingested from HuggingFace).
    -   499 "Dummy" models: Lightweight artifacts created to simulate a large registry without consuming excessive storage during testing.
-   **Client Simulation**: A Python script (`performance_test_client.py`) simulates **100 concurrent clients**.
-   **Workload**: Each client performs the following actions:
    1.  **Metadata Retrieval**: Fetches metadata for a randomly assigned model from the registry.
    2.  **Artifact Download**: Downloads the model content (ZIP file) using the URL provided in the metadata.

### Execution
The test is triggered via the `/performance_test` endpoint to populate the registry, followed by the execution of the client script.

## Measurements

We measure the following metrics to assess system performance:

-   **Throughput**: The number of successful requests processed per second (req/s).
-   **Latency**: The time taken to complete a full cycle (Metadata Retrieval + Download).
    -   **Mean Latency**: The average time taken.
    -   **Median Latency**: The middle value, representing typical performance.
    -   **99th Percentile (p99) Latency**: The time under which 99% of requests complete, indicating tail latency performance.

### Baseline Results (Pre-Optimization)
*Measurements taken with 100 concurrent clients on EC2 (Average of 5 iterations).*

-   **Total Requests**: 100
-   **Throughput**: 56.23 req/s
-   **Mean Latency**: 0.8896 s
-   **Median Latency**: 0.9017 s
-   **p99 Latency**: 1.5233 s

## Bottleneck Identification

### 1. S3 Connection Pool Limits
**Identification**: 
The throughput of ~56 req/s with 100 clients suggests that requests are queuing. The default `boto3` client configuration has a `max_pool_connections` of 10. With 100 concurrent clients trying to download files simultaneously, 90% of them would be blocked waiting for a connection to S3, significantly increasing latency (especially tail latency).

**Optimization**: 
We modified `fastapi_app/services/s3_service.py` to create a global `boto3` client with a custom `Config` that sets `max_pool_connections=100`. This ensures that each concurrent worker can immediately obtain a connection to S3 without waiting.

**Effect**: 
This is expected to linearize the throughput up to the network bandwidth limit of the EC2 instance, reducing the gap between Median and p99 latency.

### 2. SQLite Database Contention
**Identification**: 
The application uses SQLite for metadata storage. By default, SQLite allows only one writer at a time and has a limited timeout for acquiring locks. With 100 clients, even read operations can contend if the default journaling mode is used, leading to increased latency during the "Metadata Retrieval" phase.

**Optimization**: 
We updated `fastapi_app/database.py` to:
1.  Enable **Write-Ahead Logging (WAL)** mode (`PRAGMA journal_mode=WAL`). WAL allows simultaneous readers and writers, significantly improving concurrency.
2.  Increase the connection `timeout` to 30 seconds to prevent "database is locked" errors under high load.

**Effect**: 
WAL mode allows metadata retrieval to proceed in parallel with any background writes (e.g., audit logging), reducing the latency for the initial metadata fetch and improving overall system responsiveness.

## Component Selection Experiment

To evaluate the effect of different underlying components on system performance, we implemented a configurable architecture that allows selecting the storage, database, and logging backends via environment variables.

### 1. Storage Backend: S3 vs. Local Filesystem
**Configuration**: `USE_LOCAL_STORAGE` (true/false)

-   **Local Storage**: Saves artifacts to a local directory.
    -   *Pros*: Eliminates network latency, faster for development.
    -   *Cons*: Not scalable across multiple instances, limited by local disk space.
-   **S3**: Offloads storage to AWS S3.
    -   *Pros*: Infinite scalability, high durability, accessible by distributed instances.
    -   *Cons*: Introduces network latency for uploads/downloads.

**Implementation**:
The `StorageAdapter` in `fastapi_app/services/storage_adapter.py` exposes a unified interface (`save_to_storage`, `get_from_storage`). It conditionally delegates to `local_storage_service` or `s3_service` based on the environment variable, ensuring the rest of the application remains agnostic to the storage layer.

### 2. Database Backend: SQLite vs. DynamoDB
**Configuration**: `DB_TYPE` (sqlite/dynamodb)

-   **SQLite** (Default): Uses a local SQLite file.
    -   *Pros*: Extremely low latency for reads, simple to deploy.
    -   *Cons*: Limited write scalability (single writer lock), stateful (tied to instance).
-   **DynamoDB**: Uses AWS DynamoDB.
    -   *Pros*: High availability, linear scalability for reads/writes, serverless.
    -   *Cons*: Higher base latency due to network round-trips.

**Implementation**:
We created a `DynamoDBAdapter` in `fastapi_app/db_dynamo.py`. The `fastapi_app/services/artifact_service.py` module uses the `DB_TYPE` variable to switch between executing SQL queries against SQLite and calling the DynamoDB adapter methods.

### 3. Logging: Local vs. CloudWatch
**Configuration**: `ENABLE_CLOUDWATCH` (true/false)

-   **Local Logging**: Writes to standard output (Console/File).
    -   *Pros*: Zero network overhead, simple debugging.
    -   *Cons*: Logs are ephemeral and lost if the container restarts, hard to search across instances.
-   **CloudWatch**: Streams logs to AWS CloudWatch.
    -   *Pros*: Centralized, persistent, searchable logs; metrics integration.
    -   *Cons*: Slight performance overhead for log shipping, cost.

**Implementation**:
In `fastapi_app/main.py`, the application checks `ENABLE_CLOUDWATCH`. If enabled, it attaches a `watchtower.CloudWatchLogHandler` to the root logger, automatically capturing and streaming all application logs to the configured AWS Log Group.

### Experiment Results: Storage Backend Performance

We evaluated the performance impact of switching from the S3 backend (with connection pooling) to Local Storage, while keeping the SQLite WAL database configuration constant.

#### Results (Local Storage)
*Measurements taken with 100 concurrent clients (Average of 5 iterations).*

-   **Throughput**: **242.94 req/s** (vs 110.02 req/s with S3)
-   **Mean Latency**: **0.1389 s**
-   **Median Latency**: **0.1521 s**
-   **p99 Latency**: **0.1976 s**

#### Analysis
Switching to local storage yielded a **120% increase in throughput** and significantly reduced tail latency compared to the optimized S3 configuration. This demonstrates that for single-instance deployments where storage capacity is effectively unlimited, local filesystem access remains vastly superior to network-based object storage in terms of raw I/O performance. However, S3 remains the preferred choice for production due to its durability and scalability across distributed instances.

### Experiment Results: Logging Performance

We evaluated the performance impact of enabling CloudWatch logging vs. Local logging (standard output) only. Both tests used the baseline S3 and SQLite WAL configuration.

#### Results (CloudWatch Disabled)
*Measurements taken with 100 concurrent clients (Average of 5 iterations).*

-   **Throughput**: **114.66 req/s** (vs 110.02 req/s with CloudWatch enabled)
-   **Mean Latency**: **0.1835 s** (vs 0.1822 s)
-   **Median Latency**: **0.1761 s** (vs 0.1738 s)
-   **p99 Latency**: **0.3734 s** (vs 0.3756 s)

#### Analysis
Disabling CloudWatch logging resulted in a negligible change in performance metrics. The throughput is slightly higher (+4%), but the latency metrics are statistically identical. This confirms that the correct implementation of CloudWatch logging (using `watchtower`'s background threads) does not block the main application event loop and effectively decouples log shipping from request processing. Thus, enabling CloudWatch for production observability incurs almost no performance penalty.

### Experiment Results: Database Backend Performance

We evaluated the performance impact of switching from the default SQLite (with WAL mode) to AWS DynamoDB.

#### Results (DynamoDB)
*Measurements taken with 100 concurrent clients (Average of 5 iterations).*

-   **Throughput**: **64.81 req/s** (vs 110.02 req/s with SQLite)
-   **Mean Latency**: **1.1923 s** (vs 0.1822 s)
-   **Median Latency**: **1.2253 s** (vs 0.1738 s)
-   **p99 Latency**: **1.6287 s** (vs 0.3756 s)

#### Analysis
Performance significantly degraded when switching to DynamoDB, with **41% lower throughput** and **6.5x higher mean latency**. This degradation is primarily attributed to the network overhead of every database operation and potentially reaching the default provisioned capacity limits of the DynamoDB table. While DynamoDB offers superior availability and scalability for distributed deployments, for this specific single-instance high-throughput scenario, the local SQLite database (optimized with WAL mode) provides substantially better performance closer to the metal.

## Post-Optimization Results

After applying the S3 connection pool increase and enabling SQLite WAL mode, we re-ran the performance test on the EC2 environment.

### Results
*Measurements taken with 100 concurrent clients (Average of 5 iterations).*

-   **Total Requests**: 100
-   **Throughput**: **110.02 req/s** (↑ 96%)
-   **Mean Latency**: **0.1822 s** (↓ 80%)
-   **Median Latency**: **0.1738 s** (↓ 81%)
-   **p99 Latency**: **0.3756 s** (↓ 75%)

### Conclusion
The optimizations yielded significant improvements across all metrics.
-   **Throughput** nearly doubled, reaching 110 req/s, which indicates that the system is now processing requests extremely efficiently.
-   **Latency** dropped by over 80%, confirming that the queuing bottlenecks in S3 connections and database locks were successfully resolved.
-   **Tail Latency (p99)** improved dramatically, showing that the system is much more stable under load.

### Future Work
While the current performance is excellent for the tested load, further scalability could be achieved by:
1.  **Asynchronous Database Driver**: Switching from `sqlite3` to `aiosqlite` (or `asyncpg` for Postgres) to fully leverage FastAPI's async capabilities and prevent blocking the event loop during database operations.
2.  **Caching**: Implementing a Redis cache for frequently accessed artifact metadata to reduce database load.
3.  **CDN**: Using CloudFront to cache and serve artifact downloads closer to users, reducing S3 bandwidth usage and latency.
