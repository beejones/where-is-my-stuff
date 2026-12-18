# Example inventory

This folder contains ten synthetic Container and Item records for previewing
the compact GitHub QR-label concept. No personal data or real serial or
registration numbers are used.

Each QR image opens the matching Markdown record on this repository's `main`
branch. The links resolve after these files are committed to the default
branch. The QR image is stored beside the media for its entity; the entity
Markdown path stays short:

```text
https://github.com/beejones/where-is-my-stuff/blob/main/examples/inventory/e/EX01.md
```

The container tree has two roots:

```text
Home Workshop
└── Garage
    ├── Tool Cabinet
    │   ├── Cordless Drill
    │   ├── Driver Bit Set
    │   └── Battery Pack
    └── Torque Wrench

Family Car
├── Tire Pressure Gauge
└── Jump Starter
```

The IDs are short, fixed example IDs for comparing QR sizes; they are not the
production ID-generation policy. Each URL is 84 bytes and encodes as a
version-5 QR code with medium error correction. The initial draft's longer
`inventory/entities/<id>/entity.md` URL with an 11-character ID is 96 bytes.
Scan a PNG with a phone or QR reader and check that its decoded URL ends in
the same `examples/inventory/e/<id>.md` path as the record.

## Records

| ID | Type | Name | Location |
| --- | --- | --- | --- |
| EX01 | Container | Home Workshop | Root |
| EX02 | Container | Garage | Home Workshop |
| EX03 | Container | Tool Cabinet | Home Workshop / Garage |
| EX04 | Container | Family Car | Root |
| EX05 | Item | Cordless Drill | Home Workshop / Garage / Tool Cabinet |
| EX06 | Item | Driver Bit Set | Home Workshop / Garage / Tool Cabinet |
| EX07 | Item | Battery Pack | Home Workshop / Garage / Tool Cabinet |
| EX08 | Item | Torque Wrench | Home Workshop / Garage |
| EX09 | Item | Tire Pressure Gauge | Family Car |
| EX10 | Item | Jump Starter | Family Car |
