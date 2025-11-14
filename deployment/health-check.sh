#!/bin/bash
# Health check script for ECE 461 FastAPI Server
# Can be used for monitoring, alerting, or as part of load balancer health checks

set -e

# Configuration
API_URL="${1:-http://localhost:8000}"
TIMEOUT=10
RETRY_COUNT=3
RETRY_DELAY=2

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "=== ECE 461 API Health Check ==="
echo "API URL: $API_URL"
echo ""

# Function to check endpoint
check_endpoint() {
    local endpoint=$1
    local expected_status=$2
    local description=$3
    
    echo -n "Checking $description ($endpoint)... "
    
    for i in $(seq 1 $RETRY_COUNT); do
        response=$(curl -s -o /dev/null -w "%{http_code}" --connect-timeout $TIMEOUT "$API_URL$endpoint" 2>/dev/null || echo "000")
        
        if [ "$response" = "$expected_status" ]; then
            echo -e "${GREEN}✓ OK${NC} (HTTP $response)"
            return 0
        fi
        
        if [ $i -lt $RETRY_COUNT ]; then
            sleep $RETRY_DELAY
        fi
    done
    
    echo -e "${RED}✗ FAIL${NC} (HTTP $response, expected $expected_status)"
    return 1
}

# Track failures
FAILURES=0

# Check basic health endpoint
if ! check_endpoint "/health" "200" "Health endpoint"; then
    FAILURES=$((FAILURES + 1))
fi

# Check tracks endpoint
if ! check_endpoint "/tracks" "200" "Tracks endpoint"; then
    FAILURES=$((FAILURES + 1))
fi

# Check API docs (FastAPI auto-generated)
if ! check_endpoint "/docs" "200" "API documentation"; then
    FAILURES=$((FAILURES + 1))
fi

# Optional: Check if service is responsive
echo -n "Checking response time... "
START_TIME=$(date +%s%N)
response=$(curl -s "$API_URL/health" 2>/dev/null || echo "")
END_TIME=$(date +%s%N)
RESPONSE_TIME=$(( (END_TIME - START_TIME) / 1000000 ))

if [ $RESPONSE_TIME -lt 1000 ]; then
    echo -e "${GREEN}✓ OK${NC} (${RESPONSE_TIME}ms)"
elif [ $RESPONSE_TIME -lt 3000 ]; then
    echo -e "${YELLOW}⚠ SLOW${NC} (${RESPONSE_TIME}ms)"
else
    echo -e "${RED}✗ TIMEOUT${NC} (${RESPONSE_TIME}ms)"
    FAILURES=$((FAILURES + 1))
fi

# Check systemd service status (if running locally)
if systemctl is-active --quiet ece461-api 2>/dev/null; then
    echo -e "Service status: ${GREEN}✓ Running${NC}"
    
    # Check memory usage
    MEM_USAGE=$(systemctl show ece461-api --property=MemoryCurrent --value 2>/dev/null || echo "0")
    if [ "$MEM_USAGE" != "0" ]; then
        MEM_MB=$((MEM_USAGE / 1024 / 1024))
        echo "Memory usage: ${MEM_MB}MB"
    fi
else
    if [ "$API_URL" = "http://localhost:8000" ]; then
        echo -e "Service status: ${YELLOW}⚠ Not found or not running${NC}"
    fi
fi

# Summary
echo ""
echo "=== Summary ==="
if [ $FAILURES -eq 0 ]; then
    echo -e "${GREEN}All checks passed!${NC}"
    exit 0
else
    echo -e "${RED}$FAILURES check(s) failed!${NC}"
    exit 1
fi
