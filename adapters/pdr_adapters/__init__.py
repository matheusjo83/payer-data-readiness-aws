"""Adapters that run the pinned upstream workload through the workload contract (docs/06).

Standard library only, so they run in any image and in the repository's unit tests; boto3 is
imported lazily where object storage is touched.
"""
