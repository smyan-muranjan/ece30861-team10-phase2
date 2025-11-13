#!/bin/bash
# Development run script for FastAPI application

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${GREEN}Starting FastAPI Trustworthy Model Registry...${NC}"

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo -e "${YELLOW}Virtual environment not found. Creating...${NC}"
    python3 -m venv venv
    echo -e "${GREEN}Virtual environment created.${NC}"
fi

# Activate virtual environment
echo -e "${YELLOW}Activating virtual environment...${NC}"
source venv/bin/activate

# Install dependencies if needed
if [ ! -f "venv/bin/uvicorn" ]; then
    echo -e "${YELLOW}Installing dependencies...${NC}"
    pip install -r requirements.txt
    echo -e "${GREEN}Dependencies installed.${NC}"
fi

# Create data directory if it doesn't exist
mkdir -p data

# Load environment variables if .env exists
if [ -f ".env" ]; then
    echo -e "${YELLOW}Loading environment variables from .env${NC}"
    export $(cat .env | grep -v '^#' | xargs)
else
    echo -e "${YELLOW}No .env file found. Using defaults.${NC}"
    export DB_DIR="./data"
    export AWS_BUCKET="ece461-p2-registry"
    export AWS_REGION="us-east-1"
    export LOG_LEVEL="INFO"
fi

# Set PYTHONPATH to include parent directory (for src/ imports) and current directory
export PYTHONPATH="${PYTHONPATH}:$(dirname $(pwd)):$(pwd)"

# Run the application
echo -e "${GREEN}Starting server on http://0.0.0.0:8000${NC}"
echo -e "${GREEN}API Documentation: http://localhost:8000/docs${NC}"
echo -e "${YELLOW}Press Ctrl+C to stop${NC}"
echo ""

# Change to parent directory and run as a module
cd "$(dirname $(pwd))"
uvicorn fastapi_app.main:app --reload --host 0.0.0.0 --port 8000
