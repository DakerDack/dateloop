# Formal V0 dataset handoff

Use the final immutable dataset ID from A's approved private handoff. C withdrew its earlier candidate ID before publication. A generated the ID for the published dataset and retained the reviewed freeze for audit history. [ID ownership decision](https://github.com/DakerDack/dateloop/issues/5#issuecomment-7064135802)

B receives the original `formal-upload-inventory.v2` file, final dataset ID, and independent SHA-256 values for the inventory and manifest through the private channel. B has confirmed the inventory hash and resolved OCR crop layout compatibility. Gate 1 still requires B to verify the remote train and validation data. Locked test remains reserved for final evaluation. [B handoff acknowledgment](https://github.com/DakerDack/dateloop/pull/18#issuecomment-7076124230)

C passed the independent Gate 2 data checks for the manifest, locked test, and all 7,289 remote objects. Dataset acceptance leaves model admission, deployment, and rollback checks pending until B delivers trained artifacts and metrics. [C acceptance](https://github.com/DakerDack/dateloop/issues/5#issuecomment-7076167301)

Keep live dataset details, object identifiers, hashes, and credentials in the approved private channels.
