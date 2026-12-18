Yes. There are several open-source projects that come very close to what you describe. However, your idea has one additional requirement that makes it particularly interesting: **using a private GitHub repository as the permanent, structured archive, with one Markdown document per physical item.**

I would approach this slightly differently from a conventional inventory application.

# 1. Best open-source candidates

I found four interesting projects.

## 1. HomeBox — My first recommendation



GitHub: [HomeBox repository](https://github.com/sysadminsmedia/homebox?utm_source=chatgpt.com)

HomeBox is specifically designed for household inventory management.

Features:
- Hierarchical locations.
- Individual item records.
- QR code generation for items.
- Photos and document attachments.
- Tags and categories.
- Custom fields.
- Search functionality.
- Self-hosted using Docker.
- SQLite or PostgreSQL storage.

Importantly, HomeBox is actively maintained by SysAdminsMedia. The original project was discontinued, so make sure you use this maintained version.

**Advantages:** Very close to your requirements, particularly individual item QR codes. [GitHub](https://github.com/sysadminsmedia/homebox/blob/main/docs/src/content/docs/en/index.mdx?utm_source=chatgpt.com)

## 2. Kept — Particularly interesting for your containers



GitHub: [Kept repository](https://github.com/keptinventory/kept?utm_source=chatgpt.com)

This is an interesting newer project.

Features:
- Rooms, shelves, furniture and containers.
- Unlimited nested storage locations.
- Items with photos and documents.
- Tags and custom fields.
- QR code labels for containers.
- Smartphone scanning.
- 3D representation of your storage locations.
- Docker deployment.

One distinction: its built-in QR label functionality focuses on boxes and storage locations, rather than individual items.

It also supports Markdown notes on items. [GitHub](https://github.com/keptinventory/kept?utm_source=chatgpt.com)

## 3. HomeInventory

GitHub: [HomeInventory repository](https://github.com/asdteke/HomeInventory?utm_source=chatgpt.com)

Features:
- Rooms and nested locations.
- Boxes and their contents.
- Item photos.
- QR labels.
- Categories.
- Warranty and maintenance information.
- Backup and restore.

A good alternative, particularly if you want household inventory management with family access. [GitHub](https://github.com/asdteke/HomeInventory?utm_source=chatgpt.com)

## 4. HomeAsset

GitHub: [HomeAsset repository](https://github.com/pmitchell-dev/HomeAsset?utm_source=chatgpt.com)

Features:
- Hierarchical locations.
- Tags.
- Photos.
- Custom fields.
- Search.
- CSV export.
- Docker deployment.

However, QR code functionality is currently listed as a roadmap item, so it isn't my first choice. [GitHub](https://github.com/pmitchell-dev/HomeAsset?utm_source=chatgpt.com)

---

# 2. Your proposed architecture

I particularly like your idea of using Markdown files in GitHub.

I would separate the physical storage hierarchy from the individual item records.

For example:

```text
HOUSE
│
├── Living Room
│   │
│   ├── Cabinet 1
│   │   ├── Drawer 1
│   │   │   ├── HDMI-Cable.md
│   │   │   ├── USB-C-Cable.md
│   │   │   └── Audio-Cable.md
│   │   │
│   │   └── Drawer 2
│   │       ├── Remote-Control.md
│   │       └── Batteries.md
│   │
│   └── Cabinet 2
│
├── Garage
│   │
│   ├── Storage Box 1
│   │   ├── Network-Cables.md
│   │   └── Power-Supplies.md
│   │
│   └── Storage Box 2
│
└── Office
    │
    ├── Cabinet 1
    │   └── Drawer 1
    │       ├── USB-Hub.md
    │       └── Ethernet-Adapter.md
    │
    └── Desk
```

I would use the following naming convention:

`Room/Container/Container/Item.md`

This makes the physical location immediately visible in GitHub.

# 3. Structure of an individual Markdown document

I suggest using YAML frontmatter.

For example:

**Audio-Cable.md**

```markdown
---
id: HW-000124
name: Audio Cable
category: Audio
tags:
  - audio
  - cable
  - jack
color: Black
location:
  room: Living Room
  container1: Cabinet 1
  container2: Drawer 1
quantity: 2
status: Available
created: 2026-12-17
updated: 2026-12-17
photos:
  - photos/HW-000124-01.jpg
qr_code: HW-000124
---

# Audio Cable

## Description

Stereo audio cable, 3.5mm jack to 3.5mm jack.

## Specifications

- Connector: 3.5mm jack
- Length: 1.5m
- Color: Black

## Photos

![Audio Cable](photos/HW-000124-01.jpg)

## Notes

Used for connecting audio devices.
```

I would also include:
- Manufacturer
- Model
- Serial number (when applicable)
- Purchase date
- Warranty expiration
- Related items
- Technical specifications

Not every field needs to be populated.

---

# 4. QR code strategy

I would generate a unique QR code for every item.

For example:

`HW-000124`

The QR code should point to the item's individual page in your inventory application.

You could print labels containing:

```text
┌──────────────────────────┐
│                          │
│       AUDIO CABLE        │
│                          │
│       [ QR CODE ]        │
│                          │
│        HW-000124         │
│                          │
│ Living Room / Cabinet 1  │
│                          │
└──────────────────────────┘
```

I would also generate QR codes for containers.

This gives you two possibilities:

1. Scan a container to see everything inside.
2. Scan an individual item to see its complete information and photographs.

One important consideration: if you use a private GitHub repository, scanning a QR code that points directly to a Markdown file requires GitHub authentication. I would therefore have the QR code point to your self-hosted application, with GitHub acting as the permanent archive.

---

# 5. How I would combine HomeBox and GitHub

This is the architecture I would choose:

```text
                 SMARTPHONE
                      |
                      |
                  Scan QR
                      |
                      v
              HOME INVENTORY
                 HomeBox
                      |
          +-----------+-----------+
          |           |           |
        Items       Photos     Locations
          |           |           |
          +-----------+-----------+
                      |
                      |
                REST API
                      |
                      v
               EXPORT SERVICE
                      |
                Generate MD
                      |
                      v
              GITHUB PRIVATE
                      |
          +-----------+-----------+
          |           |           |
        Items       Photos     Structure
       (*.md)       (*.jpg)    (folders)
```

The export service would:

1. Read the HomeBox database through its API.
2. Generate one Markdown document per item.
3. Download or export the associated photographs.
4. Recreate the hierarchical folder structure.
5. Commit changes to your private GitHub repository.
6. Preserve the individual item IDs.

HomeBox provides an API, making this integration a reasonable development project.

---

# 6. My recommendation

| Requirement | HomeBox | Kept |
|---|---:|---:|
| Individual items | Yes | Yes |
| Hierarchical locations | Yes | Yes |
| Photos | Yes | Yes |
| Tags | Yes | Yes |
| Custom fields | Yes | Yes |
| QR codes for items | Yes | Not its primary label workflow |
| QR codes for containers | Yes | Yes |
| Markdown notes | No native item-file archive | Yes |
| GitHub Markdown synchronisation | Custom integration | Custom integration |
| Docker | Yes | Yes |

**I would select HomeBox as the inventory application and GitHub as the permanent Markdown archive.**

# 7. One architectural decision before proceeding

There are two ways to implement this.

**A. HomeBox + GitHub**

- HomeBox provides the web interface.
- You manage items using your smartphone or PC.
- QR codes open individual items.
- An automatic service synchronises everything into GitHub Markdown.
- GitHub becomes your version-controlled archive.

**B. GitHub as the primary database**

- Every item is a Markdown document.
- GitHub is the source of truth.
- A small web application provides a graphical interface.
- QR codes point to individual item pages.
- Photos are stored directly in GitHub.

Option B gives you complete control over the data format, but requires more development.

**My preference is A initially, but B is architecturally attractive if you want your entire inventory to remain portable, human-readable and independent of a particular inventory application.**

One question determines which architecture I would choose:

**Do you want to manage your inventory through a graphical application (like HomeBox), or would you prefer a custom web application where GitHub Markdown files are the actual database?**