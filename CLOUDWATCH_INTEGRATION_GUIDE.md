# CloudWatch Integration Guide

This guide explains how to integrate AWS CloudWatch for real-time metrics in the health dashboard.

## Overview

CloudWatch integration provides:
- **Real-time request metrics** (requests/sec, errors/sec)
- **Latency tracking** (average, p95, p99)
- **Custom metrics** (artifact uploads, database queries)
- **Historical data** for charts and analysis

## Setup

### 1. AWS Credentials

Ensure your AWS credentials are configured:

```bash
# Option 1: AWS CLI configuration
aws configure

# Option 2: Environment variables
export AWS_ACCESS_KEY_ID=your_access_key
export AWS_SECRET_ACCESS_KEY=your_secret_key
export AWS_REGION=us-east-1

# Option 3: IAM Role (if running on EC2)
# No configuration needed - uses instance role automatically
```

### 2. IAM Permissions

Your AWS user/role needs these CloudWatch permissions:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "cloudwatch:PutMetricData",
        "cloudwatch:GetMetricStatistics",
        "cloudwatch:ListMetrics"
      ],
      "Resource": "*"
    }
  ]
}
```

### 3. Enable CloudWatch

Set environment variable:

```bash
# In .env file or environment
export USE_CLOUDWATCH=true
export CLOUDWATCH_NAMESPACE=ECE461/ModelRegistry
export AWS_REGION=us-east-1
```

Or in `fastapi_app/.env`:
```ini
USE_CLOUDWATCH=true
CLOUDWATCH_NAMESPACE=ECE461/ModelRegistry
AWS_REGION=us-east-1
```

## Usage

### Publishing Metrics

The service automatically publishes metrics when enabled. You can also publish custom metrics:

```python
from fastapi_app.services.cloudwatch_service import publish_metric

# Publish a custom metric
publish_metric(
    metric_name="CustomMetric",
    value=42.5,
    unit="Count",
    dimensions={"Component": "MyComponent"}
)
```

### Automatic Metrics

The following metrics are automatically published (when CloudWatch is enabled):

1. **API Requests** (`APIRequests`)
   - Dimensions: `Route`, `StatusCode`
   - Unit: Count
   - Published on every API request

2. **API Errors** (`APIErrors`)
   - Dimensions: `Route`, `StatusCode`
   - Unit: Count
   - Published when status code >= 400

3. **API Latency** (`APILatency`)
   - Dimensions: `Route`
   - Unit: Milliseconds
   - Published on every API request

4. **Artifact Uploads** (`ArtifactUploads`)
   - Dimensions: `Type` (model/dataset/code)
   - Unit: Count

5. **Database Queries** (`DatabaseQueries`)
   - Dimensions: `QueryType`
   - Unit: Count

### Querying Metrics

Query metrics for the health dashboard:

```python
from fastapi_app.services.cloudwatch_service import get_request_metrics

# Get request metrics for last 60 minutes
metrics = get_request_metrics(window_minutes=60, period_minutes=5)
# Returns: {
#   "data": [
#     {"time": "14:00", "requests": 120, "errors": 2, "latency": 45.2},
#     {"time": "14:05", "requests": 150, "errors": 1, "latency": 42.1},
#     ...
#   ],
#   "window_start": "2025-11-23T13:00:00",
#   "window_end": "2025-11-23T14:00:00",
#   "period_minutes": 5
# }
```

## Integration with Health Dashboard

### Backend Changes

Update `fastapi_app/api/health.py` to include CloudWatch metrics:

```python
from ..services.cloudwatch_service import get_request_metrics

@router.get("/health/components", response_model=HealthComponentCollection)
async def health_components(
    windowMinutes: int = Query(60, ge=5, le=1440),
    includeTimeline: bool = Query(False),
):
    # ... existing component checks ...
    
    # Get CloudWatch metrics if enabled
    request_metrics = None
    if includeTimeline:
        try:
            request_metrics = get_request_metrics(
                window_minutes=windowMinutes,
                period_minutes=5
            )
        except Exception as e:
            logger.warning(f"Failed to get CloudWatch metrics: {e}")
    
    return HealthComponentCollection(
        components=components,
        generated_at=now,
        window_minutes=windowMinutes,
        request_metrics=request_metrics  # Add to model
    )
```

### Frontend Changes

Update `frontend/src/pages/HealthDashboard.tsx` to use real metrics:

```typescript
// Replace mockMetricsData with real data from API
const [metricsData, setMetricsData] = useState([])

useEffect(() => {
  if (includeTimeline) {
    loadHealthData() // This will include request_metrics
  }
}, [includeTimeline, windowMinutes])

// In loadHealthData:
const response = await getComponentHealth(windowMinutes, includeTimeline)
if (response.request_metrics?.data) {
  setMetricsData(response.request_metrics.data)
}
```

## Local Development

For local development without AWS:

1. **Disable CloudWatch** (default):
   ```bash
   export USE_CLOUDWATCH=false
   ```

2. **Use mock data** (already implemented in frontend)

3. **Or use LocalStack** (CloudWatch emulator):
   ```bash
   docker run -d -p 4566:4566 localstack/localstack
   export AWS_ENDPOINT_URL=http://localhost:4566
   export USE_CLOUDWATCH=true
   ```

## Cost Considerations

CloudWatch pricing (as of 2024):
- **Custom metrics**: $0.30 per metric per month
- **API requests**: $0.01 per 1,000 requests
- **Data storage**: $0.03 per GB/month

**Estimated monthly cost** for this integration:
- 10 custom metrics: $3.00
- 100,000 API requests: $1.00
- 1 GB data: $0.03
- **Total: ~$4-5/month**

## Monitoring Best Practices

1. **Use dimensions wisely**: Too many unique dimension combinations = more metrics = higher cost
2. **Set appropriate periods**: 1-minute periods cost more than 5-minute periods
3. **Clean up old metrics**: CloudWatch retains data for 15 months by default
4. **Use alarms**: Set up CloudWatch alarms for critical metrics

## Troubleshooting

### Metrics not appearing

1. Check AWS credentials:
   ```bash
   aws sts get-caller-identity
   ```

2. Check IAM permissions:
   ```bash
   aws iam get-user-policy --user-name YOUR_USER --policy-name CloudWatchAccess
   ```

3. Check CloudWatch logs:
   ```bash
   # Look for errors in application logs
   journalctl -u ece461-api | grep -i cloudwatch
   ```

4. Verify environment variable:
   ```bash
   echo $USE_CLOUDWATCH  # Should be "true"
   ```

### High latency

CloudWatch API calls add ~50-100ms latency. To reduce:
- Use async publishing (fire-and-forget)
- Batch multiple metrics in one call
- Reduce query frequency

## Example: Full Integration

See `fastapi_app/middleware/metrics_middleware.py` (to be created) for automatic request tracking.

## Next Steps

1. ✅ Set up AWS credentials
2. ✅ Enable CloudWatch (`USE_CLOUDWATCH=true`)
3. ✅ Update health endpoint to query metrics
4. ✅ Update frontend to display real charts
5. ⏩ Set up CloudWatch alarms for errors
6. ⏩ Create CloudWatch dashboards



