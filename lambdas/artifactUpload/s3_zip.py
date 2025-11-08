import boto3
import zipfile
from io import BytesIO


def zip_s3_files_streaming(bucket_name, file_keys, output_zip_key):
    """
    Stream files from S3, zip them on-the-fly, and upload back to S3.
    No local disk usage - all done in memory streams.
    """
    s3_client = boto3.client('s3')
    zip_buffer = BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
        for file_key in file_keys:
            response = s3_client.get_object(Bucket=bucket_name, Key=file_key)
            file_content = response['Body'].read()
            zip_file.writestr(file_key, file_content)
    zip_buffer.seek(0)
    s3_client.upload_fileobj(zip_buffer, bucket_name, output_zip_key, ExtraArgs={'ContentType': 'application/zip'})
    return output_zip_key
