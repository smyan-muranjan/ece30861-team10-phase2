"""
CloudWatch Metrics Service
Publishes and queries CloudWatch metrics for health dashboard
"""

import logging
import os
from datetime import datetime, timedelta
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# Check if CloudWatch is available
try:
    import boto3
    from botocore.exceptions import ClientError, BotoCoreError
    CLOUDWATCH_AVAILABLE = True
except ImportError:
    CLOUDWATCH_AVAILABLE = False
    logger.warning("boto3 not available, CloudWatch metrics disabled")

# CloudWatch namespace for our metrics
METRICS_NAMESPACE = os.environ.get("CLOUDWATCH_NAMESPACE", "ECE461/ModelRegistry")

# Whether to use CloudWatch (set to False for local development)
USE_CLOUDWATCH = os.environ.get("USE_CLOUDWATCH", "false").lower() == "true"


def get_cloudwatch_client():
    """Get CloudWatch client"""
    if not CLOUDWATCH_AVAILABLE:
        return None
    try:
        return boto3.client("cloudwatch", region_name=os.environ.get("AWS_REGION", "us-east-1"))
    except Exception as e:
        logger.error(f"Failed to create CloudWatch client: {e}")
        return None


def publish_metric(
    metric_name: str,
    value: float,
    unit: str = "Count",
    dimensions: Optional[Dict[str, str]] = None,
    namespace: str = METRICS_NAMESPACE,
) -> bool:
    """
    Publish a custom metric to CloudWatch
    
    Args:
        metric_name: Name of the metric (e.g., "APIRequests", "ErrorRate")
        value: Metric value
        unit: Unit of measurement (Count, Seconds, Bytes, Percent, etc.)
        dimensions: Optional dimensions (e.g., {"Route": "/artifact/model"})
        namespace: CloudWatch namespace
        
    Returns:
        True if published successfully, False otherwise
    """
    if not USE_CLOUDWATCH or not CLOUDWATCH_AVAILABLE:
        logger.debug(f"CloudWatch disabled, skipping metric: {metric_name}={value}")
        return False
    
    try:
        client = get_cloudwatch_client()
        if not client:
            return False
        
        metric_data = {
            "MetricName": metric_name,
            "Value": value,
            "Unit": unit,
            "Timestamp": datetime.utcnow(),
        }
        
        if dimensions:
            metric_data["Dimensions"] = [
                {"Name": k, "Value": v} for k, v in dimensions.items()
            ]
        
        client.put_metric_data(
            Namespace=namespace,
            MetricData=[metric_data]
        )
        
        logger.debug(f"Published metric: {metric_name}={value} {unit}")
        return True
        
    except (ClientError, BotoCoreError) as e:
        logger.error(f"Failed to publish metric {metric_name}: {e}")
        return False
    except Exception as e:
        logger.error(f"Unexpected error publishing metric {metric_name}: {e}")
        return False


def get_metric_statistics(
    metric_name: str,
    start_time: datetime,
    end_time: datetime,
    period: int = 300,  # 5 minutes
    statistics: List[str] = ["Average", "Sum", "Maximum"],
    dimensions: Optional[Dict[str, str]] = None,
    namespace: str = METRICS_NAMESPACE,
) -> List[Dict]:
    """
    Query CloudWatch for metric statistics
    
    Args:
        metric_name: Name of the metric
        start_time: Start of time range
        end_time: End of time range
        period: Period in seconds (must be multiple of 60)
        statistics: List of statistics to retrieve (Average, Sum, Maximum, Minimum, SampleCount)
        dimensions: Optional dimensions to filter by
        namespace: CloudWatch namespace
        
    Returns:
        List of datapoints, each with timestamp and statistics
    """
    if not USE_CLOUDWATCH or not CLOUDWATCH_AVAILABLE:
        logger.debug(f"CloudWatch disabled, returning empty data for: {metric_name}")
        return []
    
    try:
        client = get_cloudwatch_client()
        if not client:
            return []
        
        params = {
            "Namespace": namespace,
            "MetricName": metric_name,
            "StartTime": start_time,
            "EndTime": end_time,
            "Period": period,
            "Statistics": statistics,
        }
        
        if dimensions:
            params["Dimensions"] = [
                {"Name": k, "Value": v} for k, v in dimensions.items()
            ]
        
        response = client.get_metric_statistics(**params)
        
        # Sort by timestamp
        datapoints = sorted(response.get("Datapoints", []), key=lambda x: x["Timestamp"])
        
        logger.debug(f"Retrieved {len(datapoints)} datapoints for {metric_name}")
        return datapoints
        
    except (ClientError, BotoCoreError) as e:
        logger.error(f"Failed to query metric {metric_name}: {e}")
        return []
    except Exception as e:
        logger.error(f"Unexpected error querying metric {metric_name}: {e}")
        return []


def get_request_metrics(
    window_minutes: int = 60,
    period_minutes: int = 5,
) -> Dict:
    """
    Get request metrics for the health dashboard
    
    Returns:
        Dictionary with time series data for requests, errors, and latency
    """
    end_time = datetime.utcnow()
    start_time = end_time - timedelta(minutes=window_minutes)
    period = period_minutes * 60  # Convert to seconds
    
    # Get request count
    request_datapoints = get_metric_statistics(
        "APIRequests",
        start_time,
        end_time,
        period=period,
        statistics=["Sum"],
    )
    
    # Get error count
    error_datapoints = get_metric_statistics(
        "APIErrors",
        start_time,
        end_time,
        period=period,
        statistics=["Sum"],
    )
    
    # Get latency
    latency_datapoints = get_metric_statistics(
        "APILatency",
        start_time,
        end_time,
        period=period,
        statistics=["Average", "Maximum"],
    )
    
    # Combine into time series
    # Create a map of timestamps to combine metrics
    time_series = {}
    
    for dp in request_datapoints:
        ts = dp["Timestamp"].strftime("%H:%M")
        if ts not in time_series:
            time_series[ts] = {"time": ts, "requests": 0, "errors": 0, "latency": 0}
        time_series[ts]["requests"] = int(dp.get("Sum", 0))
    
    for dp in error_datapoints:
        ts = dp["Timestamp"].strftime("%H:%M")
        if ts not in time_series:
            time_series[ts] = {"time": ts, "requests": 0, "errors": 0, "latency": 0}
        time_series[ts]["errors"] = int(dp.get("Sum", 0))
    
    for dp in latency_datapoints:
        ts = dp["Timestamp"].strftime("%H:%M")
        if ts not in time_series:
            time_series[ts] = {"time": ts, "requests": 0, "errors": 0, "latency": 0}
        time_series[ts]["latency"] = round(dp.get("Average", 0), 2)
    
    # Convert to sorted list
    result = sorted(time_series.values(), key=lambda x: x["time"])
    
    return {
        "data": result,
        "window_start": start_time.isoformat(),
        "window_end": end_time.isoformat(),
        "period_minutes": period_minutes,
    }


# Convenience functions for common metrics
def record_api_request(route: str, status_code: int, latency_ms: float):
    """Record an API request"""
    publish_metric(
        "APIRequests",
        1,
        unit="Count",
        dimensions={"Route": route, "StatusCode": str(status_code)},
    )
    
    publish_metric(
        "APILatency",
        latency_ms,
        unit="Milliseconds",
        dimensions={"Route": route},
    )
    
    if status_code >= 400:
        publish_metric(
            "APIErrors",
            1,
            unit="Count",
            dimensions={"Route": route, "StatusCode": str(status_code)},
        )


def record_artifact_upload(artifact_type: str, size_bytes: int, duration_seconds: float):
    """Record artifact upload metrics"""
    publish_metric(
        "ArtifactUploads",
        1,
        unit="Count",
        dimensions={"Type": artifact_type},
    )
    
    publish_metric(
        "ArtifactUploadSize",
        size_bytes,
        unit="Bytes",
        dimensions={"Type": artifact_type},
    )
    
    publish_metric(
        "ArtifactUploadDuration",
        duration_seconds,
        unit="Seconds",
        dimensions={"Type": artifact_type},
    )


def record_database_query(query_type: str, duration_ms: float):
    """Record database query metrics"""
    publish_metric(
        "DatabaseQueries",
        1,
        unit="Count",
        dimensions={"QueryType": query_type},
    )
    
    publish_metric(
        "DatabaseQueryDuration",
        duration_ms,
        unit="Milliseconds",
        dimensions={"QueryType": query_type},
    )



