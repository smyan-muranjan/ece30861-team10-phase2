"""
Model processing utilities that integrate with existing evaluation code
"""
import zipfile
import tempfile
import sys
import json
from pathlib import Path
from typing import Dict, Any, List
import os

# Add the src directory to Python path to import existing code
current_dir = Path(__file__).parent
src_dir = current_dir.parent.parent
sys.path.insert(0, str(src_dir))

try:
    from metric_eval import MetricEval, init_metrics, init_weights
    from repo_context import RepoContext, FileInfo
    from handlers import build_model_context
except ImportError as e:
    print(f"Warning: Could not import existing modules: {e}")
    # Fallback for when running outside Lambda
    MetricEval = None
    RepoContext = None
    FileInfo = None

class ModelProcessor:
    def __init__(self, s3_client, dynamodb_client, bedrock_client=None):
        self.s3_client = s3_client
        self.dynamodb_client = dynamodb_client
        self.bedrock_client = bedrock_client
        
        # Initialize metrics if available
        if MetricEval:
            self.metrics = init_metrics()
            self.weights = init_weights()
        else:
            self.metrics = []
            self.weights = {}
    
    def evaluate_model(self, s3_key: str, model_id: str) -> Dict[str, float]:
        """
        Download model from S3, extract, and evaluate using existing metrics
        """
        try:
            # Download model from S3
            model_data = self.s3_client.download_model(s3_key)
            
            # Extract and analyze
            with tempfile.TemporaryDirectory() as temp_dir:
                temp_path = Path(temp_dir) / "model.zip"
                temp_path.write_bytes(model_data)
                
                # Extract zip file
                with zipfile.ZipFile(temp_path, 'r') as zip_ref:
                    zip_ref.extractall(temp_dir)
                
                # Analyze extracted files
                analysis = self._analyze_extracted_model(Path(temp_dir))
                
                # Create RepoContext for evaluation
                repo_context = self._create_repo_context(analysis, model_id, s3_key)
                
                # Evaluate using existing metrics
                if MetricEval and self.metrics:
                    scores = self._evaluate_with_existing_metrics(repo_context)
                else:
                    # Fallback evaluation using basic heuristics
                    scores = self._evaluate_with_heuristics(analysis)
                
                return scores
                
        except Exception as e:
            print(f"Error evaluating model {model_id}: {e}")
            # Return default scores on error
            return self._get_default_scores()
    
    def _analyze_extracted_model(self, temp_dir: Path) -> Dict[str, Any]:
        """
        Analyze the extracted model files
        """
        files = []
        readme_text = ""
        config_data = {}
        license_text = ""
        
        for file_path in temp_dir.rglob("*"):
            if file_path.is_file():
                relative_path = str(file_path.relative_to(temp_dir))
                file_size = file_path.stat().st_size
                file_ext = file_path.suffix.lower()
                
                files.append({
                    'path': relative_path,
                    'size': file_size,
                    'ext': file_ext
                })
                
                # Extract README content
                if file_path.name.lower() in ['readme.md', 'readme.txt', 'readme']:
                    try:
                        readme_text = file_path.read_text(encoding='utf-8', errors='ignore')
                    except:
                        pass
                
                # Extract config files
                if file_path.name.lower() in ['config.json', 'model_index.json', 'pytorch_model.bin']:
                    try:
                        if file_ext == '.json':
                            config_data[file_path.name] = file_path.read_text(encoding='utf-8', errors='ignore')
                        else:
                            config_data[file_path.name] = f"Binary file ({file_size} bytes)"
                    except:
                        pass
                
                # Extract license files
                if 'license' in file_path.name.lower():
                    try:
                        license_text = file_path.read_text(encoding='utf-8', errors='ignore')
                    except:
                        pass
        
        return {
            'files': files,
            'readme_text': readme_text,
            'config_data': config_data,
            'license_text': license_text,
            'total_files': len(files),
            'total_size': sum(f['size'] for f in files)
        }
    
    def _create_repo_context(self, analysis: Dict[str, Any], model_id: str, s3_key: str) -> Dict[str, Any]:
        """
        Create RepoContext for evaluation
        """
        # Create FileInfo objects if available
        file_infos = []
        if FileInfo:
            for file_data in analysis['files']:
                file_infos.append(FileInfo(
                    path=Path(file_data['path']),
                    size_bytes=file_data['size'],
                    ext=file_data['ext']
                ))
        
        # Create basic context
        context = {
            'category': 'MODEL',
            'url': f"s3://{self.s3_client.bucket}/{s3_key}",
            'hf_id': None,
            'gh_url': None,
            'host': 's3',
            'files': file_infos if file_infos else analysis['files'],
            'readme_text': analysis['readme_text'],
            'config_json': analysis['config_data'],
            'model_index': analysis['config_data'].get('model_index.json'),
            'tags': [],
            'downloads_30d': None,
            'downloads_all_time': None,
            'likes': None,
            'created_at': None,
            'last_modified': None,
            'gated': False,
            'private': False,
            'contributors': [],
            'commit_history': [],
            'fetch_logs': [],
            'cache_hits': 0,
            'api_errors': 0,
            'total_files': analysis['total_files'],
            'total_size': analysis['total_size'],
            'license_text': analysis['license_text']
        }
        
        return context
    
    def _evaluate_with_existing_metrics(self, repo_context: Dict[str, Any]) -> Dict[str, float]:
        """
        Evaluate using existing metric system
        """
        try:
            evaluator = MetricEval(self.metrics, self.weights)
            scores, latencies = evaluator.evaluate_all_timed(repo_context)
            
            # Calculate net score
            net_score = evaluator.aggregateScores(scores)
            scores['NetScore'] = net_score
            
            return scores
        except Exception as e:
            print(f"Error with existing metrics: {e}")
            return self._evaluate_with_heuristics(repo_context)
    
    def _evaluate_with_heuristics(self, analysis: Dict[str, Any]) -> Dict[str, float]:
        """
        Fallback evaluation using basic heuristics
        """
        scores = {}
        
        # Code Quality (based on file structure and README)
        code_quality = 0.0
        if analysis['readme_text']:
            code_quality += 0.3
        if analysis['total_files'] > 5:
            code_quality += 0.2
        if any('config.json' in f['path'] for f in analysis['files']):
            code_quality += 0.2
        if analysis['license_text']:
            code_quality += 0.3
        scores['CodeQuality'] = min(1.0, code_quality)
        
        # License (based on license file presence)
        scores['License'] = 1.0 if analysis['license_text'] else 0.0
        
        # Size (based on total size - smaller is better for some metrics)
        total_size_mb = analysis['total_size'] / (1024 * 1024)
        if total_size_mb < 100:
            size_score = 1.0
        elif total_size_mb < 500:
            size_score = 0.8
        elif total_size_mb < 1000:
            size_score = 0.6
        else:
            size_score = 0.4
        scores['Size'] = size_score
        
        # Ramp Up Time (based on README quality)
        if analysis['readme_text'] and len(analysis['readme_text']) > 500:
            scores['RampUpTime'] = 0.8
        elif analysis['readme_text']:
            scores['RampUpTime'] = 0.5
        else:
            scores['RampUpTime'] = 0.2
        
        # Default scores for other metrics
        scores['BusFactor'] = 0.5
        scores['CommunityRating'] = 0.5
        scores['DatasetAvailability'] = 0.0
        scores['DatasetQuality'] = 0.0
        scores['PerformanceClaims'] = 0.5
        
        # Calculate net score
        weights = {
            'CodeQuality': 0.15,
            'License': 0.10,
            'Size': 0.05,
            'RampUpTime': 0.10,
            'BusFactor': 0.15,
            'CommunityRating': 0.15,
            'DatasetAvailability': 0.10,
            'DatasetQuality': 0.10,
            'PerformanceClaims': 0.10
        }
        
        net_score = sum(scores[metric] * weight for metric, weight in weights.items())
        scores['NetScore'] = net_score
        
        return scores
    
    def _get_default_scores(self) -> Dict[str, float]:
        """
        Return default scores when evaluation fails
        """
        return {
            'CodeQuality': 0.0,
            'License': 0.0,
            'Size': 0.0,
            'RampUpTime': 0.0,
            'BusFactor': 0.0,
            'CommunityRating': 0.0,
            'DatasetAvailability': 0.0,
            'DatasetQuality': 0.0,
            'PerformanceClaims': 0.0,
            'NetScore': 0.0
        }
