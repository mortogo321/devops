"""
PySpark Data Pipeline - Infrastructure Log Processing
Demonstrates: Distributed data processing, ETL, aggregations, optimizations
"""
from pyspark.sql import SparkSession
from pyspark.sql.functions import (
    col, when, lit, count, sum as spark_sum, avg, max as spark_max,
    min as spark_min, window, to_timestamp, from_json, explode,
    regexp_extract, split, trim, lower, udf, broadcast
)
from pyspark.sql.types import (
    StructType, StructField, StringType, IntegerType,
    TimestampType, DoubleType, ArrayType, MapType
)
from pyspark.sql.window import Window
from datetime import datetime, timedelta
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class InfrastructureLogPipeline:
    """
    PySpark pipeline for processing infrastructure logs.
    Designed for distributed processing on Kubernetes/EMR/Databricks.
    """

    def __init__(self, app_name: str = "InfraLogPipeline"):
        """Initialize Spark session with optimized configurations."""
        self.spark = SparkSession.builder \
            .appName(app_name) \
            .config("spark.sql.adaptive.enabled", "true") \
            .config("spark.sql.adaptive.coalescePartitions.enabled", "true") \
            .config("spark.sql.shuffle.partitions", "auto") \
            .config("spark.serializer", "org.apache.spark.serializer.KryoSerializer") \
            .config("spark.sql.parquet.compression.codec", "snappy") \
            .config("spark.dynamicAllocation.enabled", "true") \
            .getOrCreate()

        self.spark.sparkContext.setLogLevel("WARN")
        logger.info(f"Spark session initialized: {app_name}")

    def get_log_schema(self) -> StructType:
        """Define schema for infrastructure logs."""
        return StructType([
            StructField("timestamp", StringType(), True),
            StructField("level", StringType(), True),
            StructField("service", StringType(), True),
            StructField("host", StringType(), True),
            StructField("message", StringType(), True),
            StructField("request_id", StringType(), True),
            StructField("duration_ms", IntegerType(), True),
            StructField("status_code", IntegerType(), True),
            StructField("user_agent", StringType(), True),
            StructField("ip_address", StringType(), True),
            StructField("metadata", MapType(StringType(), StringType()), True)
        ])

    def read_logs(self, source_path: str, file_format: str = "json") -> "DataFrame":
        """
        Read logs from various sources.
        Supports: JSON, Parquet, CSV, Delta Lake
        """
        schema = self.get_log_schema()

        if file_format == "json":
            df = self.spark.read \
                .schema(schema) \
                .json(source_path)
        elif file_format == "parquet":
            df = self.spark.read.parquet(source_path)
        elif file_format == "delta":
            df = self.spark.read.format("delta").load(source_path)
        else:
            raise ValueError(f"Unsupported format: {file_format}")

        logger.info(f"Loaded {df.count()} records from {source_path}")
        return df

    def clean_and_transform(self, df: "DataFrame") -> "DataFrame":
        """
        Clean and transform log data.
        - Parse timestamps
        - Normalize fields
        - Extract useful information
        """
        return df \
            .withColumn("timestamp", to_timestamp(col("timestamp"))) \
            .withColumn("level", upper(trim(col("level")))) \
            .withColumn("service", lower(trim(col("service")))) \
            .withColumn("is_error", when(col("level").isin(["ERROR", "FATAL"]), True).otherwise(False)) \
            .withColumn("is_slow", when(col("duration_ms") > 1000, True).otherwise(False)) \
            .withColumn("hour", hour(col("timestamp"))) \
            .withColumn("date", to_date(col("timestamp"))) \
            .filter(col("timestamp").isNotNull())

    def calculate_service_metrics(self, df: "DataFrame") -> "DataFrame":
        """
        Calculate aggregated metrics per service.
        Used for monitoring dashboards and alerting.
        """
        return df.groupBy("service", "date", "hour") \
            .agg(
                count("*").alias("total_requests"),
                spark_sum(when(col("is_error"), 1).otherwise(0)).alias("error_count"),
                avg("duration_ms").alias("avg_duration_ms"),
                spark_max("duration_ms").alias("max_duration_ms"),
                spark_min("duration_ms").alias("min_duration_ms"),
                percentile_approx("duration_ms", 0.95).alias("p95_duration_ms"),
                percentile_approx("duration_ms", 0.99).alias("p99_duration_ms"),
                countDistinct("host").alias("unique_hosts"),
                countDistinct("request_id").alias("unique_requests")
            ) \
            .withColumn("error_rate", col("error_count") / col("total_requests") * 100)

    def detect_anomalies(self, df: "DataFrame") -> "DataFrame":
        """
        Detect anomalies using statistical methods.
        Flags services with unusual error rates or latencies.
        """
        # Calculate rolling averages
        window_spec = Window \
            .partitionBy("service") \
            .orderBy("date", "hour") \
            .rowsBetween(-24, -1)  # Previous 24 hours

        return df \
            .withColumn("rolling_avg_duration", avg("avg_duration_ms").over(window_spec)) \
            .withColumn("rolling_avg_errors", avg("error_rate").over(window_spec)) \
            .withColumn(
                "duration_anomaly",
                when(col("avg_duration_ms") > col("rolling_avg_duration") * 2, True).otherwise(False)
            ) \
            .withColumn(
                "error_anomaly",
                when(col("error_rate") > col("rolling_avg_errors") * 3, True).otherwise(False)
            )

    def calculate_sli_metrics(self, df: "DataFrame") -> "DataFrame":
        """
        Calculate Service Level Indicator (SLI) metrics.
        Used for SLO tracking and reporting.
        """
        return df.groupBy("service", "date") \
            .agg(
                # Availability SLI
                (spark_sum(when(col("status_code") < 500, 1).otherwise(0)) /
                 count("*") * 100).alias("availability_pct"),

                # Latency SLI (% requests under 200ms)
                (spark_sum(when(col("duration_ms") < 200, 1).otherwise(0)) /
                 count("*") * 100).alias("latency_sli_pct"),

                # Throughput
                count("*").alias("total_requests"),

                # Error budget burn rate
                spark_sum(when(col("is_error"), 1).otherwise(0)).alias("errors")
            )

    def write_results(self, df: "DataFrame", output_path: str,
                      file_format: str = "parquet", mode: str = "overwrite"):
        """
        Write processed data to storage.
        Supports partitioning for efficient querying.
        """
        if file_format == "parquet":
            df.write \
                .mode(mode) \
                .partitionBy("date") \
                .parquet(output_path)
        elif file_format == "delta":
            df.write \
                .format("delta") \
                .mode(mode) \
                .partitionBy("date") \
                .save(output_path)

        logger.info(f"Results written to {output_path}")

    def run_pipeline(self, source_path: str, output_path: str):
        """Execute the full pipeline."""
        logger.info("Starting infrastructure log pipeline...")

        # Read raw logs
        raw_logs = self.read_logs(source_path)

        # Transform
        cleaned_logs = self.clean_and_transform(raw_logs)
        cleaned_logs.cache()  # Cache for multiple aggregations

        # Calculate metrics
        service_metrics = self.calculate_service_metrics(cleaned_logs)
        anomalies = self.detect_anomalies(service_metrics)
        sli_metrics = self.calculate_sli_metrics(cleaned_logs)

        # Write results
        self.write_results(service_metrics, f"{output_path}/service_metrics")
        self.write_results(anomalies, f"{output_path}/anomalies")
        self.write_results(sli_metrics, f"{output_path}/sli_metrics")

        # Cleanup
        cleaned_logs.unpersist()

        logger.info("Pipeline completed successfully")

    def stop(self):
        """Stop Spark session."""
        self.spark.stop()
        logger.info("Spark session stopped")


# Additional utility functions for distributed processing

def broadcast_lookup_table(spark: SparkSession, lookup_data: dict) -> "Broadcast":
    """
    Broadcast small lookup tables for efficient joins.
    Use for dimension tables, configuration, etc.
    """
    return spark.sparkContext.broadcast(lookup_data)


def optimize_dataframe(df: "DataFrame", num_partitions: int = None) -> "DataFrame":
    """
    Optimize DataFrame for better performance.
    - Repartition based on data size
    - Coalesce for small datasets
    """
    current_partitions = df.rdd.getNumPartitions()

    if num_partitions:
        if num_partitions < current_partitions:
            return df.coalesce(num_partitions)
        else:
            return df.repartition(num_partitions)

    return df


if __name__ == "__main__":
    # Example usage
    pipeline = InfrastructureLogPipeline("DevOps-Log-Pipeline")

    try:
        # Run pipeline (paths would be S3/ADLS/GCS in production)
        pipeline.run_pipeline(
            source_path="s3a://logs-bucket/raw/",
            output_path="s3a://logs-bucket/processed/"
        )
    finally:
        pipeline.stop()
