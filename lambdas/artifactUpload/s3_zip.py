import boto3
import zipfile
import logging
from io import BytesIO
import struct
import zlib
import time

logger = logging.getLogger()


class StreamingZipToS3:
    """
    Create a zip file by streaming directly to S3 using multipart upload.
    Files are read from S3, compressed on-the-fly, and uploaded in chunks.
    """
    
    def __init__(self, bucket_name, output_key, chunk_size=10 * 1024 * 1024):
        self.s3_client = boto3.client('s3')
        self.bucket_name = bucket_name
        self.output_key = output_key
        self.chunk_size = chunk_size  # 10MB chunks
        
        # Start multipart upload
        self.multipart = self.s3_client.create_multipart_upload(
            Bucket=bucket_name,
            Key=output_key,
            ContentType='application/zip'
        )
        self.upload_id = self.multipart['UploadId']
        self.parts = []
        self.part_number = 1
        self.buffer = BytesIO()
    
    def _flush_buffer(self, final=False):
        """Upload buffer to S3 when it exceeds chunk_size or on final flush."""
        if self.buffer.tell() == 0:
            return
        
        # Only upload if buffer is large enough or this is the final flush
        if self.buffer.tell() >= self.chunk_size or final:
            self.buffer.seek(0)
            
            response = self.s3_client.upload_part(
                Bucket=self.bucket_name,
                Key=self.output_key,
                PartNumber=self.part_number,
                UploadId=self.upload_id,
                Body=self.buffer.read()
            )
            
            self.parts.append({
                'PartNumber': self.part_number,
                'ETag': response['ETag']
            })
            
            logger.info(f"Uploaded part {self.part_number} of zip file ({self.buffer.tell()} bytes)")
            
            self.part_number += 1
            self.buffer = BytesIO()
    
    def _write_to_buffer(self, data):
        """Write data to buffer and flush if needed."""
        self.buffer.write(data)
        if self.buffer.tell() >= self.chunk_size:
            self._flush_buffer()
    
    def add_file_from_s3(self, s3_key, arcname=None):
        """
        Add a file from S3 to the zip, streaming it without loading fully into memory.
        
        Args:
            s3_key: S3 key of the file to add
            arcname: Name to use in the zip archive (defaults to s3_key)
        """
        if arcname is None:
            arcname = s3_key
        
        logger.info(f"Adding {s3_key} to zip as {arcname}")
        
        # Get file metadata
        try:
            head = self.s3_client.head_object(Bucket=self.bucket_name, Key=s3_key)
            file_size = head['ContentLength']
            mod_time = head.get('LastModified', time.gmtime())
        except Exception as e:
            logger.warning(f"Skipping {s3_key}: {e}")
            return
        
        # Convert modification time to DOS format
        if hasattr(mod_time, 'timetuple'):
            date_time = mod_time.timetuple()[:6]
        else:
            date_time = time.localtime(mod_time)[:6]
        
        dosdate = (date_time[0] - 1980) << 9 | date_time[1] << 5 | date_time[2]
        dostime = date_time[3] << 11 | date_time[4] << 5 | (date_time[5] // 2)
        
        # Create ZIP local file header
        extra = b''
        filename_bytes = arcname.encode('utf-8')
        
        # We'll use data descriptor since we're streaming
        flag_bits = 0x08  # Use data descriptor
        
        local_header = struct.pack(
            '<4sHHHHHIIIHH',
            b'PK\x03\x04',  # Local file header signature
            20,  # Version needed to extract (2.0)
            flag_bits,  # General purpose bit flag
            8,  # Compression method (8 = deflate)
            dostime,  # Last mod file time
            dosdate,  # Last mod file date
            0,  # CRC-32 (will be in data descriptor)
            0,  # Compressed size (will be in data descriptor)
            0,  # Uncompressed size (will be in data descriptor)
            len(filename_bytes),  # Filename length
            len(extra)  # Extra field length
        )
        
        self._write_to_buffer(local_header)
        self._write_to_buffer(filename_bytes)
        self._write_to_buffer(extra)
        
        # Stream and compress file content
        crc = 0
        compressed_size = 0
        compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
        
        # Stream file from S3 in chunks
        response = self.s3_client.get_object(Bucket=self.bucket_name, Key=s3_key)
        stream = response['Body']
        
        read_size = 1024 * 1024  # Read 1MB at a time
        
        while True:
            chunk = stream.read(read_size)
            if not chunk:
                break
            
            crc = zlib.crc32(chunk, crc) & 0xFFFFFFFF
            compressed_chunk = compressor.compress(chunk)
            if compressed_chunk:
                self._write_to_buffer(compressed_chunk)
                compressed_size += len(compressed_chunk)
        
        # Flush compressor
        compressed_chunk = compressor.flush()
        if compressed_chunk:
            self._write_to_buffer(compressed_chunk)
            compressed_size += len(compressed_chunk)
        
        # Write data descriptor
        data_descriptor = struct.pack(
            '<4sIII',
            b'PK\x07\x08',  # Data descriptor signature
            crc,  # CRC-32
            compressed_size,  # Compressed size
            file_size  # Uncompressed size
        )
        
        self._write_to_buffer(data_descriptor)
        
        logger.info(f"Added {arcname} to zip (original: {file_size}, compressed: {compressed_size})")
        
        # Store for central directory
        return {
            'filename': filename_bytes,
            'extra': extra,
            'dostime': dostime,
            'dosdate': dosdate,
            'crc': crc,
            'compressed_size': compressed_size,
            'uncompressed_size': file_size,
            'flag_bits': flag_bits
        }
    
    def finalize(self, file_entries):
        """
        Write central directory and finalize the zip file.
        
        Args:
            file_entries: List of file entry dicts from add_file_from_s3
        """
        logger.info("Writing central directory...")
        
        central_dir_start = self.buffer.tell()
        central_dir_size = 0
        
        # Write central directory entries
        for entry in file_entries:
            if entry is None:
                continue
            
            central_header = struct.pack(
                '<4sHHHHHHIIIHHHHHII',
                b'PK\x01\x02',  # Central directory signature
                20,  # Version made by
                20,  # Version needed to extract
                entry['flag_bits'],  # General purpose bit flag
                8,  # Compression method
                entry['dostime'],  # Last mod file time
                entry['dosdate'],  # Last mod file date
                entry['crc'],  # CRC-32
                entry['compressed_size'],  # Compressed size
                entry['uncompressed_size'],  # Uncompressed size
                len(entry['filename']),  # Filename length
                len(entry['extra']),  # Extra field length
                0,  # File comment length
                0,  # Disk number start
                0,  # Internal file attributes
                0,  # External file attributes
                0  # Relative offset of local header
            )
            
            self._write_to_buffer(central_header)
            self._write_to_buffer(entry['filename'])
            self._write_to_buffer(entry['extra'])
            central_dir_size += len(central_header) + len(entry['filename']) + len(entry['extra'])
        
        # Write end of central directory
        end_of_central_dir = struct.pack(
            '<4sHHHHIIH',
            b'PK\x05\x06',  # End of central directory signature
            0,  # Disk number
            0,  # Disk number with central directory
            len(file_entries),  # Number of entries on this disk
            len(file_entries),  # Total number of entries
            central_dir_size,  # Size of central directory
            central_dir_start,  # Offset of central directory
            0  # Comment length
        )
        
        self._write_to_buffer(end_of_central_dir)
        
        # Final flush
        self._flush_buffer(final=True)
        
        # Complete multipart upload
        self.s3_client.complete_multipart_upload(
            Bucket=self.bucket_name,
            Key=self.output_key,
            UploadId=self.upload_id,
            MultipartUpload={'Parts': self.parts}
        )
        
        logger.info(f"Zip file finalized: {self.output_key}")


def zip_s3_files_streaming(bucket_name, file_keys, output_zip_key):
    """
    Stream files from S3, zip them on-the-fly using multipart upload.
    No memory accumulation - files are streamed and compressed directly to S3.
    
    Args:
        bucket_name: S3 bucket name
        file_keys: List of S3 keys to include in zip
        output_zip_key: S3 key for output zip file
    
    Returns:
        output_zip_key
    """
    logger.info(f"Creating streaming zip with {len(file_keys)} files...")
    
    zipper = StreamingZipToS3(bucket_name, output_zip_key)
    file_entries = []
    
    try:
        for file_key in file_keys:
            # Extract meaningful archive name (remove temp prefix)
            if 'tmp_artifacts/' in file_key:
                arcname = file_key.split('tmp_artifacts/', 1)[1]
                # Remove timestamp part
                parts = arcname.split('/', 1)
                if len(parts) > 1:
                    arcname = parts[1]
            else:
                arcname = file_key
            
            entry = zipper.add_file_from_s3(file_key, arcname)
            file_entries.append(entry)
        
        zipper.finalize(file_entries)
        logger.info(f"Successfully created zip: {output_zip_key}")
        
        return output_zip_key
        
    except Exception as e:
        # Abort multipart upload on error
        logger.error(f"Failed to create zip: {e}")
        try:
            zipper.s3_client.abort_multipart_upload(
                Bucket=bucket_name,
                Key=output_zip_key,
                UploadId=zipper.upload_id
            )
        except:
            pass
        raise
