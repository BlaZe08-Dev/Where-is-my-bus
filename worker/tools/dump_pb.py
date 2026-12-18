"""Debug helper: read FeedMessage bytes on stdin, print entity count and the first 3 vehicles.

    curl -s localhost:8090/api/realtime/VehiclePositions.pb?key=x | python -m worker.tools.dump_pb
"""
import sys

from google.transit import gtfs_realtime_pb2


def main() -> None:
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(sys.stdin.buffer.read())
    print(f"header.timestamp={feed.header.timestamp} entities={len(feed.entity)}")
    for e in list(feed.entity)[:3]:
        v = e.vehicle
        print(f"  vehicle={v.vehicle.id} trip={v.trip.trip_id!r} route={v.trip.route_id} "
              f"ts={v.timestamp} lat={v.position.latitude:.5f} lon={v.position.longitude:.5f}")


if __name__ == "__main__":
    main()
