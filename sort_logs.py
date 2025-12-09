import os
import sys


def sort_log_file():
    """
    Sorts a log file based on the timestamp at the beginning of each line.
    """
    input_path = None
    output_path = None

    if len(sys.argv) > 1:
        input_path = sys.argv[1]
        if len(sys.argv) > 2:
            output_path = sys.argv[2]
    else:
        input_path = input("Enter the path to the log file: ").strip()
        # Remove quotes if the user added them
        if input_path.startswith("'") and input_path.endswith("'"):
            input_path = input_path[1:-1]
        elif input_path.startswith('"') and input_path.endswith('"'):
            input_path = input_path[1:-1]

    file_path = input_path

    if not os.path.exists(file_path):
        print(f"Error: File not found at {file_path}")
        return

    try:
        with open(file_path, "r") as f:
            lines = f.readlines()

        # Group lines into entries
        entries = []
        current_entry = []

        for line in lines:
            # Check if line starts with a timestamp (YYYY-MM-DD)
            # Adjust the check based on the specific format if needed.
            # Here we assume it starts with "20" (for 20xx year) as seen in the user's file.
            if line.startswith("20"):
                if current_entry:
                    entries.append("".join(current_entry))
                current_entry = [line]
            else:
                current_entry.append(line)

        # Append the last entry
        if current_entry:
            entries.append("".join(current_entry))

        # Sort entries.
        # Since the timestamp is at the start of the entry string,
        # lexicographical sort works for ISO 8601.
        sorted_entries = sorted(entries)

        # Construct output filename if not provided
        if not output_path:
            dir_name = os.path.dirname(file_path)
            base_name = os.path.basename(file_path)
            name, ext = os.path.splitext(base_name)
            output_path = os.path.join(dir_name, f"{name}_sorted{ext}")

        with open(output_path, "w") as f:
            for entry in sorted_entries:
                f.write(entry)

        print(f"Successfully sorted logs. Output saved to: {output_path}")

    except Exception as e:
        print(f"An error occurred: {e}")


if __name__ == "__main__":
    sort_log_file()
