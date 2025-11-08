import json

def lambda_handler(event, context):
    tracks_data = {
        "plannedTracks": [
            "Performance track"
        ]
    }
    return {
        "statusCode": 200,
        "headers": {
            "Content-Type": "application/json"
        },
        "body": json.dumps(tracks_data)
    }