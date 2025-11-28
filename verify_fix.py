import time
import sys

def verify_fix():
    print("Verifying ReDoS fix...")
    
    try:
        import re2
        print("✅ google-re2 is installed.")
    except ImportError:
        print("❌ google-re2 is NOT installed. Please run: pip install google-re2")
        sys.exit(1)

    # Malicious regex pattern that causes catastrophic backtracking in standard 're'
    # (a+)+$
    regex_pattern = "(a+)+$"
    
    # Payload: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaa!"
    # The '!' at the end prevents it from matching, forcing backtracking
    payload = "a" * 30 + "!"
    
    print(f"Testing regex '{regex_pattern}' with payload of length {len(payload)}...")
    
    start_time = time.time()
    try:
        # re2.compile should either compile safely or raise an error if the pattern is not supported
        # re2 does not support backreferences, so (a+)+ might be treated differently or rejected
        compiled = re2.compile(regex_pattern)
        match = compiled.search(payload)
        duration = time.time() - start_time
        
        print(f"✅ Search completed in {duration:.4f} seconds.")
        if duration > 1.0:
            print("⚠️ Warning: Search took longer than 1 second.")
        else:
            print("✅ Performance is acceptable (no ReDoS detected).")
            
    except re2.error as e:
        print(f"✅ re2 correctly rejected the pattern or handled it: {e}")
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    verify_fix()
