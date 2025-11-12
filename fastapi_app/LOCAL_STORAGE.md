# Local Development Mode

## 🏠 Running Without AWS/S3

The FastAPI backend can now run in **local development mode** - no AWS credentials or S3 bucket required!

### Quick Start

1. **Set the environment variable:**
   ```bash
   # Edit fastapi_app/.env and set:
   USE_LOCAL_STORAGE=true
   LOCAL_STORAGE_DIR=./local_storage
   ```

2. **Start the server:**
   ```bash
   cd fastapi_app
   ./dev_run.sh
   ```

3. **That's it!** The server will now:
   - ✅ Download artifacts to `./local_storage/` instead of S3
   - ✅ Create ZIP files locally
   - ✅ Generate `file://` URLs for downloads instead of presigned S3 URLs
   - ✅ Work completely offline (after initial GitHub/HuggingFace downloads)

### How It Works

The backend automatically detects the `USE_LOCAL_STORAGE` flag and switches between:

| Feature | S3 Mode (Production) | Local Mode (Development) |
|---------|---------------------|--------------------------|
| **Artifact Storage** | S3 bucket | `./local_storage/` directory |
| **Download URLs** | Presigned S3 URLs (1-hour expiry) | `file://` URLs (absolute paths) |
| **ZIP Creation** | In-memory, uploaded to S3 | Written to local disk |
| **Dependencies** | Requires AWS credentials | No AWS needed! |

### Storage Structure

When running locally, artifacts are stored in:

```
fastapi_app/
├── local_storage/
│   ├── model/
│   │   ├── bert-base/
│   │   │   ├── hf/
│   │   │   │   ├── pytorch_model.bin
│   │   │   │   ├── config.json
│   │   │   │   └── ...
│   ├── dataset/
│   │   ├── my-dataset/
│   │   │   └── ...
│   └── downloads/
│       ├── artifact-1.zip
│       ├── artifact-2.zip
│       └── ...
```

### Example: Upload an Artifact

```bash
# Upload a GitHub repository (stores locally)
curl -X POST http://localhost:8000/artifact/code \
  -H "Content-Type: application/json" \
  -H "X-Authorization: bearer test-token" \
  -d '{
    "data": {
      "url": "https://github.com/octocat/Hello-World"
    }
  }'

# Files will be downloaded to: ./local_storage/code/Hello-World/gh/
# ZIP will be created at: ./local_storage/downloads/artifact-X.zip
```

### Switching to Production (S3) Mode

When deploying to production:

1. **Update `.env`:**
   ```bash
   USE_LOCAL_STORAGE=false
   AWS_BUCKET=ece461-p2-registry
   AWS_REGION=us-east-1
   ```

2. **Set AWS credentials:**
   ```bash
   export AWS_ACCESS_KEY_ID=your-key
   export AWS_SECRET_ACCESS_KEY=your-secret
   # Or use EC2 instance role
   ```

3. **Restart server** - it will automatically use S3

### Benefits of Local Mode

✅ **Faster Development** - No S3 upload/download latency  
✅ **Offline Capable** - Work without internet (after initial downloads)  
✅ **Easier Debugging** - Inspect files directly in `./local_storage/`  
✅ **No AWS Costs** - No S3 storage or request charges  
✅ **Simpler Setup** - No AWS account or credentials needed  
✅ **Perfect for Testing** - Run full integration tests locally  

### Limitations

⚠️ **Local mode is for development only:**
- Files stored on disk (not durable for production)
- No distributed access (single server only)
- `file://` URLs only work on the same machine
- Not suitable for deployment

For production deployments, use S3 mode (`USE_LOCAL_STORAGE=false`).

### Environment Variables Reference

```bash
# Storage Mode
USE_LOCAL_STORAGE=true          # true = local disk, false = S3
LOCAL_STORAGE_DIR=./local_storage  # Where to store files locally

# AWS (only needed if USE_LOCAL_STORAGE=false)
AWS_BUCKET=ece461-p2-registry
AWS_REGION=us-east-1

# Database
DB_DIR=./data

# Logging
LOG_LEVEL=INFO
```

### Troubleshooting

**Q: Server won't start in local mode?**  
A: Make sure `python-dotenv` and `huggingface-hub` are installed:
```bash
pip install python-dotenv huggingface-hub
```

**Q: Where are my files stored?**  
A: Check `./local_storage/` directory. Each artifact gets its own subdirectory.

**Q: Can I use both modes?**  
A: No, you must choose one mode per server instance. Use local for development, S3 for production.

**Q: How do I clear local storage?**  
A: Simply delete the directory:
```bash
rm -rf ./local_storage
```

---

Happy coding! 🚀
