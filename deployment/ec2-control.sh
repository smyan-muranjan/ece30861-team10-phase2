#!/bin/bash
# EC2 Instance Control Script for ECE 461 Project
# Helps you start/stop your instance to save money

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
CONFIG_FILE="$HOME/.ece461-ec2-config"

# Function to save config
save_config() {
    echo "INSTANCE_ID=$1" > "$CONFIG_FILE"
    echo "AWS_REGION=${2:-us-east-1}" >> "$CONFIG_FILE"
    chmod 600 "$CONFIG_FILE"
    echo -e "${GREEN}✓ Configuration saved to $CONFIG_FILE${NC}"
}

# Function to load config
load_config() {
    if [ -f "$CONFIG_FILE" ]; then
        source "$CONFIG_FILE"
        return 0
    fi
    return 1
}

# Function to get instance ID interactively
get_instance_id() {
    echo -e "${YELLOW}No configuration found.${NC}"
    echo -e "Please enter your EC2 instance ID (e.g., i-0abcd1234efgh5678):"
    read -r INSTANCE_ID
    
    echo -e "AWS Region [us-east-1]:"
    read -r AWS_REGION
    AWS_REGION=${AWS_REGION:-us-east-1}
    
    save_config "$INSTANCE_ID" "$AWS_REGION"
}

# Function to get instance state
get_state() {
    aws ec2 describe-instances \
        --instance-ids "$INSTANCE_ID" \
        --region "$AWS_REGION" \
        --query 'Reservations[0].Instances[0].State.Name' \
        --output text 2>/dev/null
}

# Function to get instance info
get_info() {
    aws ec2 describe-instances \
        --instance-ids "$INSTANCE_ID" \
        --region "$AWS_REGION" \
        --query 'Reservations[0].Instances[0].[InstanceId,InstanceType,State.Name,PublicDnsName,PublicIpAddress]' \
        --output table 2>/dev/null
}

# Function to start instance
start_instance() {
    echo -e "${BLUE}Starting instance $INSTANCE_ID...${NC}"
    
    STATE=$(get_state)
    
    if [ "$STATE" = "running" ]; then
        echo -e "${GREEN}✓ Instance is already running${NC}"
        show_url
        return 0
    fi
    
    aws ec2 start-instances \
        --instance-ids "$INSTANCE_ID" \
        --region "$AWS_REGION" > /dev/null
    
    echo -e "${YELLOW}⏳ Waiting for instance to start...${NC}"
    
    # Wait for running state
    for i in {1..30}; do
        STATE=$(get_state)
        if [ "$STATE" = "running" ]; then
            break
        fi
        echo -n "."
        sleep 2
    done
    
    echo ""
    
    if [ "$STATE" = "running" ]; then
        echo -e "${GREEN}✓ Instance started successfully${NC}"
        sleep 5  # Wait for services to initialize
        show_url
    else
        echo -e "${RED}✗ Failed to start instance (current state: $STATE)${NC}"
        exit 1
    fi
}

# Function to stop instance
stop_instance() {
    echo -e "${BLUE}Stopping instance $INSTANCE_ID...${NC}"
    
    STATE=$(get_state)
    
    if [ "$STATE" = "stopped" ]; then
        echo -e "${GREEN}✓ Instance is already stopped${NC}"
        return 0
    fi
    
    aws ec2 stop-instances \
        --instance-ids "$INSTANCE_ID" \
        --region "$AWS_REGION" > /dev/null
    
    echo -e "${YELLOW}⏳ Waiting for instance to stop...${NC}"
    
    # Wait for stopped state
    for i in {1..30}; do
        STATE=$(get_state)
        if [ "$STATE" = "stopped" ]; then
            break
        fi
        echo -n "."
        sleep 2
    done
    
    echo ""
    
    if [ "$STATE" = "stopped" ]; then
        echo -e "${GREEN}✓ Instance stopped successfully${NC}"
        echo -e "${YELLOW}💰 You're now saving money! (~$0.08/hour)${NC}"
    else
        echo -e "${RED}✗ Failed to stop instance (current state: $STATE)${NC}"
        exit 1
    fi
}

# Function to show status
show_status() {
    STATE=$(get_state)
    
    echo -e "\n${BLUE}═══════════════════════════════════════${NC}"
    echo -e "${BLUE}   ECE 461 EC2 Instance Status${NC}"
    echo -e "${BLUE}═══════════════════════════════════════${NC}\n"
    
    if [ -z "$STATE" ]; then
        echo -e "${RED}✗ Cannot connect to AWS or instance not found${NC}"
        echo -e "${YELLOW}  Instance ID: $INSTANCE_ID${NC}"
        echo -e "${YELLOW}  Region: $AWS_REGION${NC}"
        exit 1
    fi
    
    # Color-code status
    case "$STATE" in
        "running")
            STATUS="${GREEN}● RUNNING${NC}"
            ;;
        "stopped")
            STATUS="${RED}○ STOPPED${NC}"
            ;;
        "pending")
            STATUS="${YELLOW}⧗ STARTING${NC}"
            ;;
        "stopping")
            STATUS="${YELLOW}⧗ STOPPING${NC}"
            ;;
        *)
            STATUS="${YELLOW}? $STATE${NC}"
            ;;
    esac
    
    echo -e "Status:      $STATUS"
    echo -e "Instance ID: ${BLUE}$INSTANCE_ID${NC}"
    echo -e "Region:      ${BLUE}$AWS_REGION${NC}"
    
    if [ "$STATE" = "running" ]; then
        DNS=$(aws ec2 describe-instances \
            --instance-ids "$INSTANCE_ID" \
            --region "$AWS_REGION" \
            --query 'Reservations[0].Instances[0].PublicDnsName' \
            --output text 2>/dev/null)
        
        IP=$(aws ec2 describe-instances \
            --instance-ids "$INSTANCE_ID" \
            --region "$AWS_REGION" \
            --query 'Reservations[0].Instances[0].PublicIpAddress' \
            --output text 2>/dev/null)
        
        echo -e "Public DNS:  ${GREEN}$DNS${NC}"
        echo -e "Public IP:   ${GREEN}$IP${NC}"
        echo -e "\n${BLUE}API Endpoints:${NC}"
        echo -e "  Health:    ${GREEN}http://$DNS/health${NC}"
        echo -e "  Docs:      ${GREEN}http://$DNS/docs${NC}"
        echo -e "  Tracks:    ${GREEN}http://$DNS/tracks${NC}"
        
        echo -e "\n${BLUE}SSH Command:${NC}"
        echo -e "  ${YELLOW}ssh -i ~/.ssh/ece461-key.pem ec2-user@$DNS${NC}"
        
        # Calculate running time and cost
        LAUNCH_TIME=$(aws ec2 describe-instances \
            --instance-ids "$INSTANCE_ID" \
            --region "$AWS_REGION" \
            --query 'Reservations[0].Instances[0].LaunchTime' \
            --output text 2>/dev/null)
        
        if [ -n "$LAUNCH_TIME" ]; then
            LAUNCH_EPOCH=$(date -j -f "%Y-%m-%dT%H:%M:%S" "${LAUNCH_TIME:0:19}" "+%s" 2>/dev/null || echo "")
            if [ -n "$LAUNCH_EPOCH" ]; then
                NOW_EPOCH=$(date +%s)
                SECONDS=$((NOW_EPOCH - LAUNCH_EPOCH))
                HOURS=$((SECONDS / 3600))
                MINUTES=$(((SECONDS % 3600) / 60))
                COST=$(echo "scale=2; $SECONDS / 3600 * 0.0832" | bc)
                
                echo -e "\n${YELLOW}Running time: ${HOURS}h ${MINUTES}m${NC}"
                echo -e "${YELLOW}Estimated cost: \$$COST${NC}"
            fi
        fi
    fi
    
    echo -e "\n${BLUE}═══════════════════════════════════════${NC}\n"
}

# Function to show URL
show_url() {
    DNS=$(aws ec2 describe-instances \
        --instance-ids "$INSTANCE_ID" \
        --region "$AWS_REGION" \
        --query 'Reservations[0].Instances[0].PublicDnsName' \
        --output text 2>/dev/null)
    
    if [ -n "$DNS" ] && [ "$DNS" != "None" ]; then
        echo -e "\n${GREEN}✓ Your API is available at:${NC}"
        echo -e "  ${BLUE}http://$DNS/health${NC}"
        echo -e "  ${BLUE}http://$DNS/docs${NC}"
        echo -e "\n${YELLOW}⚠️  Remember to update GitHub secret 'PRODUCTION_API_URL' if DNS changed${NC}"
    fi
}

# Function to show help
show_help() {
    echo -e "${BLUE}ECE 461 EC2 Control Script${NC}\n"
    echo "Usage: $0 [command]"
    echo ""
    echo "Commands:"
    echo "  start     - Start the EC2 instance"
    echo "  stop      - Stop the EC2 instance (save money)"
    echo "  status    - Show instance status and info"
    echo "  restart   - Restart the instance"
    echo "  info      - Show detailed instance information"
    echo "  logs      - SSH and show recent logs"
    echo "  config    - Reconfigure instance ID and region"
    echo "  help      - Show this help message"
    echo ""
    echo "Examples:"
    echo "  $0 start          # Start instance before class"
    echo "  $0 status         # Check if running"
    echo "  $0 stop           # Stop after work (saves money)"
    echo "  $0 logs           # View recent logs"
    echo ""
    echo "Cost Savings:"
    echo "  Running 24/7:      ~\$60/month"
    echo "  8 hours/day:       ~\$20/month (saves \$40)"
    echo "  4 hours/day:       ~\$10/month (saves \$50)"
    echo ""
}

# Main script
main() {
    # Check if AWS CLI is installed
    if ! command -v aws &> /dev/null; then
        echo -e "${RED}✗ AWS CLI not found. Please install it first:${NC}"
        echo "  https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html"
        exit 1
    fi
    
    # Load or get configuration
    if ! load_config; then
        get_instance_id
    fi
    
    # Parse command
    COMMAND=${1:-status}
    
    case "$COMMAND" in
        start)
            start_instance
            ;;
        stop)
            stop_instance
            ;;
        status)
            show_status
            ;;
        restart)
            echo -e "${BLUE}Restarting instance...${NC}"
            stop_instance
            sleep 5
            start_instance
            ;;
        info)
            get_info
            ;;
        logs)
            DNS=$(aws ec2 describe-instances \
                --instance-ids "$INSTANCE_ID" \
                --region "$AWS_REGION" \
                --query 'Reservations[0].Instances[0].PublicDnsName' \
                --output text 2>/dev/null)
            
            if [ -n "$DNS" ] && [ "$DNS" != "None" ]; then
                echo -e "${BLUE}Connecting to $DNS...${NC}"
                ssh -i ~/.ssh/ece461-key.pem ec2-user@"$DNS" "journalctl -u ece461-api -n 50 --no-pager"
            else
                echo -e "${RED}✗ Instance not running or no public DNS${NC}"
            fi
            ;;
        config)
            get_instance_id
            ;;
        help|--help|-h)
            show_help
            ;;
        *)
            echo -e "${RED}✗ Unknown command: $COMMAND${NC}"
            echo ""
            show_help
            exit 1
            ;;
    esac
}

# Run main function
main "$@"
