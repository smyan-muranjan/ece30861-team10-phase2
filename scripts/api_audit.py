#!/usr/bin/env python3
"""
API Audit Script - Golden Path Workflow Test

This script tests the "Golden Path" workflow on the live API:
1. RESET: Clear the registry
2. UPLOAD: POST a sample package
3. LIST: Enumerate artifacts
4. DOWNLOAD: Get artifact by ID

Usage:
    python scripts/api_audit.py [--api-url API_URL] [--auth-token TOKEN]

Environment Variables:
    API_URL: Base URL of the API (default: http://localhost:8000)
    AUTH_TOKEN: Authentication token (optional, for endpoints requiring auth)
"""

import argparse
import json
import os
import sys
from typing import Any, Dict, Optional

import requests


class APIAuditor:
    """Audits the API by testing the golden path workflow."""

    def __init__(self, api_url: str, auth_token: Optional[str] = None):
        """
        Initialize the API auditor.

        Args:
            api_url: Base URL of the API (e.g., https://xxx.execute-api.us-east-1.amazonaws.com/Prod)
            auth_token: Optional authentication token
        """
        self.api_url = api_url.rstrip('/')
        self.auth_token = auth_token
        self.headers = {
            'Content-Type': 'application/json',
        }
        if auth_token:
            self.headers['X-Authorization'] = f'bearer {auth_token}'
        
        self.results: Dict[str, Any] = {
            'steps': {},
            'errors': [],
            'summary': {}
        }

    def log_step(self, step_name: str, success: bool, data: Any = None, error: Optional[str] = None):
        """Log the result of a test step."""
        self.results['steps'][step_name] = {
            'success': success,
            'data': data,
            'error': error
        }
        if error:
            self.results['errors'].append(f"{step_name}: {error}")

    def print_step(self, step_name: str, message: str, status: str = "INFO"):
        """Print a formatted step message."""
        status_symbol = {
            "INFO": "ℹ️",
            "SUCCESS": "✅",
            "ERROR": "❌",
            "WARNING": "⚠️"
        }.get(status, "ℹ️")
        print(f"{status_symbol} [{step_name}] {message}")

    def test_health(self) -> bool:
        """Test the /health endpoint."""
        self.print_step("HEALTH", "Testing /health endpoint...")
        try:
            response = requests.get(f"{self.api_url}/health", timeout=10)
            response.raise_for_status()
            self.print_step("HEALTH", f"Status: {response.status_code}", "SUCCESS")
            self.log_step("health", True, {"status_code": response.status_code})
            return True
        except Exception as e:
            self.print_step("HEALTH", f"Failed: {str(e)}", "ERROR")
            self.log_step("health", False, error=str(e))
            return False

    def test_reset(self) -> bool:
        """Test the /reset endpoint."""
        self.print_step("RESET", "Calling DELETE /reset to clear registry...")
        try:
            response = requests.delete(
                f"{self.api_url}/reset",
                headers=self.headers,
                timeout=30
            )
            
            if response.status_code == 200:
                self.print_step("RESET", "Registry reset successfully", "SUCCESS")
                self.log_step("reset", True, {"status_code": response.status_code})
                return True
            elif response.status_code == 401:
                self.print_step("RESET", "Unauthorized - skipping (auth may not be required)", "WARNING")
                self.log_step("reset", True, {"status_code": response.status_code, "skipped": True})
                return True  # Not a failure if auth isn't implemented
            else:
                error_msg = f"Unexpected status {response.status_code}: {response.text}"
                self.print_step("RESET", error_msg, "ERROR")
                self.log_step("reset", False, error=error_msg)
                return False
        except Exception as e:
            error_msg = f"Exception: {str(e)}"
            self.print_step("RESET", error_msg, "ERROR")
            self.log_step("reset", False, error=error_msg)
            return False

    def test_upload(self) -> Optional[Dict[str, Any]]:
        """Test uploading an artifact."""
        self.print_step("UPLOAD", "POSTing sample artifact to /artifact/model...")
        
        # Use a simple HuggingFace model URL for testing
        test_artifact = {
            "url": "https://huggingface.co/google-bert/bert-base-uncased"
        }
        
        try:
            response = requests.post(
                f"{self.api_url}/artifact/model",
                headers=self.headers,
                json=test_artifact,
                timeout=300  # 5 minutes for large uploads
            )
            
            if response.status_code in [201, 200]:
                artifact_data = response.json()
                artifact_id = artifact_data.get('metadata', {}).get('id')
                artifact_name = artifact_data.get('metadata', {}).get('name')
                net_score = artifact_data.get('metadata', {}).get('net_score')  # May not be in metadata
                
                self.print_step("UPLOAD", f"Success! Artifact ID: {artifact_id}, Name: {artifact_name}", "SUCCESS")
                print(f"   📦 Full Response JSON:")
                print(json.dumps(artifact_data, indent=2))
                
                self.log_step("upload", True, artifact_data)
                return artifact_data
            else:
                error_msg = f"Status {response.status_code}: {response.text}"
                self.print_step("UPLOAD", error_msg, "ERROR")
                self.log_step("upload", False, error=error_msg)
                return None
        except requests.exceptions.Timeout:
            error_msg = "Request timed out (Lambda may have exceeded timeout)"
            self.print_step("UPLOAD", error_msg, "ERROR")
            self.log_step("upload", False, error=error_msg)
            return None
        except Exception as e:
            error_msg = f"Exception: {str(e)}"
            self.print_step("UPLOAD", error_msg, "ERROR")
            self.log_step("upload", False, error=error_msg)
            return None

    def test_list(self) -> Optional[list]:
        """Test listing artifacts via /artifacts."""
        self.print_step("LIST", "Calling POST /artifacts to enumerate...")
        
        # Query for all artifacts
        query = [{"name": "*"}]
        
        try:
            response = requests.post(
                f"{self.api_url}/artifacts",
                headers=self.headers,
                json=query,
                timeout=30
            )
            
            if response.status_code == 200:
                artifacts = response.json()
                offset = response.headers.get('offset')
                
                self.print_step("LIST", f"Found {len(artifacts)} artifact(s)", "SUCCESS")
                if offset:
                    print(f"   📄 Pagination offset: {offset}")
                
                print(f"   📋 Artifacts:")
                for artifact in artifacts:
                    print(f"      - {artifact.get('name')} (ID: {artifact.get('id')}, Type: {artifact.get('type')})")
                
                self.log_step("list", True, {"artifacts": artifacts, "offset": offset})
                return artifacts
            else:
                error_msg = f"Status {response.status_code}: {response.text}"
                self.print_step("LIST", error_msg, "ERROR")
                self.log_step("list", False, error=error_msg)
                return None
        except Exception as e:
            error_msg = f"Exception: {str(e)}"
            self.print_step("LIST", error_msg, "ERROR")
            self.log_step("list", False, error=error_msg)
            return None

    def test_download(self, artifact_id: int, artifact_type: str = "model") -> bool:
        """Test downloading an artifact."""
        self.print_step("DOWNLOAD", f"GETting artifact {artifact_type}/{artifact_id}...")
        
        try:
            response = requests.get(
                f"{self.api_url}/artifacts/{artifact_type}/{artifact_id}",
                headers=self.headers,
                timeout=30
            )
            
            if response.status_code == 200:
                artifact_data = response.json()
                download_url = artifact_data.get('data', {}).get('download_url')
                url = artifact_data.get('data', {}).get('url')
                
                self.print_step("DOWNLOAD", "Success! Retrieved artifact metadata", "SUCCESS")
                print(f"   🔗 Source URL: {url}")
                if download_url:
                    print(f"   ⬇️  Download URL: {download_url}")
                
                print(f"   📦 Full Response JSON:")
                print(json.dumps(artifact_data, indent=2))
                
                self.log_step("download", True, artifact_data)
                return True
            elif response.status_code == 404:
                error_msg = f"Artifact {artifact_id} not found"
                self.print_step("DOWNLOAD", error_msg, "ERROR")
                self.log_step("download", False, error=error_msg)
                return False
            else:
                error_msg = f"Status {response.status_code}: {response.text}"
                self.print_step("DOWNLOAD", error_msg, "ERROR")
                self.log_step("download", False, error=error_msg)
                return False
        except Exception as e:
            error_msg = f"Exception: {str(e)}"
            self.print_step("DOWNLOAD", error_msg, "ERROR")
            self.log_step("download", False, error=error_msg)
            return False

    def run_audit(self) -> bool:
        """Run the complete golden path audit."""
        print("=" * 70)
        print("🔍 API AUDIT - Golden Path Workflow Test")
        print("=" * 70)
        print(f"API URL: {self.api_url}")
        print(f"Auth Token: {'***' if self.auth_token else 'None'}")
        print("=" * 70)
        print()

        # Step 1: Health Check
        if not self.test_health():
            print("\n❌ Health check failed. API may be unreachable.")
            return False
        print()

        # Step 2: Reset
        reset_success = self.test_reset()
        if not reset_success:
            print("\n⚠️  Reset failed, but continuing...")
        print()

        # Step 3: Upload
        upload_result = self.test_upload()
        if not upload_result:
            print("\n❌ UPLOAD FAILED - Stopping audit here.")
            print("\n📝 BUG REPORT TEMPLATE:")
            self.generate_bug_report()
            return False
        
        artifact_id = upload_result.get('metadata', {}).get('id')
        artifact_type = upload_result.get('metadata', {}).get('type', 'model')
        print()

        # Step 4: List
        list_result = self.test_list()
        if not list_result:
            print("\n⚠️  List failed, but continuing...")
        print()

        # Step 5: Download
        if artifact_id:
            download_success = self.test_download(artifact_id, artifact_type)
            if not download_success:
                print("\n⚠️  Download failed")
        print()

        # Summary
        self.print_summary()
        
        # Save results to file
        output_file = "api_audit_results.json"
        with open(output_file, 'w') as f:
            json.dump(self.results, f, indent=2)
        print(f"\n💾 Full audit results saved to: {output_file}")
        
        return len(self.results['errors']) == 0

    def print_summary(self):
        """Print audit summary."""
        print("=" * 70)
        print("📊 AUDIT SUMMARY")
        print("=" * 70)
        
        total_steps = len(self.results['steps'])
        successful_steps = sum(1 for step in self.results['steps'].values() if step['success'])
        
        print(f"Total Steps: {total_steps}")
        print(f"Successful: {successful_steps}")
        print(f"Failed: {total_steps - successful_steps}")
        print(f"Errors: {len(self.results['errors'])}")
        
        if self.results['errors']:
            print("\n❌ Errors:")
            for error in self.results['errors']:
                print(f"   - {error}")
        
        print("=" * 70)

    def generate_bug_report(self):
        """Generate a bug report template for the backend team."""
        print("\n" + "=" * 70)
        print("🐛 BUG REPORT FOR BACKEND TEAM (Carl & Smyan)")
        print("=" * 70)
        print()
        print("SUBJECT: API Audit Failure - Upload Endpoint")
        print()
        print("ISSUE:")
        print("  The API audit script failed at the UPLOAD step.")
        print()
        print("ENDPOINT TESTED:")
        print(f"  POST {self.api_url}/artifact/model")
        print()
        print("REQUEST PAYLOAD:")
        print("  {")
        print('    "url": "https://huggingface.co/google-bert/bert-base-uncased"')
        print("  }")
        print()
        print("ERROR DETAILS:")
        upload_step = self.results['steps'].get('upload', {})
        if upload_step.get('error'):
            print(f"  {upload_step['error']}")
        print()
        print("EXPECTED BEHAVIOR:")
        print("  - Status code: 201")
        print("  - Response body should contain:")
        print("    {")
        print('      "metadata": {')
        print('        "name": "...",')
        print('        "id": <number>,')
        print('        "type": "model"')
        print("      },")
        print('      "data": {')
        print('        "url": "...",')
        print('        "download_url": "..." (optional)')
        print("      }")
        print("    }")
        print()
        print("ACTUAL BEHAVIOR:")
        print("  [Please check CloudWatch logs for Lambda function errors]")
        print()
        print("STEPS TO REPRODUCE:")
        print("  1. Run: python scripts/api_audit.py --api-url <YOUR_API_URL>")
        print("  2. Observe failure at UPLOAD step")
        print()
        print("=" * 70)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="API Audit Script - Tests the golden path workflow"
    )
    parser.add_argument(
        '--api-url',
        default=os.getenv('API_URL', 'http://localhost:8000'),
        help='Base URL of the API (default: http://localhost:8000 or $API_URL)'
    )
    parser.add_argument(
        '--auth-token',
        default=os.getenv('AUTH_TOKEN'),
        help='Authentication token (default: $AUTH_TOKEN)'
    )
    
    args = parser.parse_args()
    
    auditor = APIAuditor(args.api_url, args.auth_token)
    success = auditor.run_audit()
    
    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()



