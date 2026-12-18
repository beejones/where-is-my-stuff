# Where Is My Stuff?
## Project Plan — Version 0.7

## 1. Vision

Build an open-source, Python-based home inventory and organisation system.

The application allows users to catalogue physical objects, organise them into containers and nested containers, and find them quickly using search or QR codes.

The fundamental principles:

- Git is the authoritative storage.
- Markdown is the data format.
- Every entity has a permanent identity.
- There are only two entity types: Container and Item.
- Every entity has a QR code.
- QR codes point directly to GitHub Markdown documents.
- Both public and private GitHub repositories are supported.
- GitHub manages access to QR-linked documents.
- WIMS manages access to its own application.
- The backend exposes all functionality through REST APIs.
- The frontend is completely decoupled from the backend.
- The Python backend manages inventory data, Git operations and synchronisation.

**The Git repository is the permanent inventory archive. The REST API provides access to the inventory. The frontend is a client of that API.**

## 2. Data model and physical organisation

### 2.1 Two entity types

The application has a unified Entity model with two types:

1. Container
2. Item

There is no separate Location entity.

A location is simply a Container with a particular `container_type`.

Examples:

| Name | Entity type | Container type |
|---|---|---|
| House Belgium | Container | Property |
| Garage | Container | Room |
| Office | Container | Room |
| Shelving Unit A | Container | Shelving |
| Cabinet 1 | Container | Cabinet |
| Drawer 1 | Container | Drawer |
| Box 001 | Container | Storage Box |
| Toolbox | Container | Toolbox |
| Bosch Drill | Item | N/A |
| Bosch Batteries | Item | N/A |
| Network Switch | Item | N/A |

Container types must be extensible. Users should be able to define their own types.

### 2.2 Hierarchical organisation

Containers can contain other containers and items.

Items cannot contain children.

Example:

    My Inventory
      |
      +-- House Belgium (Container)
      |     |
      |     +-- Garage (Container)
      |     |     |
      |     |     +-- Shelving Unit A (Container)
      |     |     |     |
      |     |     |     +-- Box 001 (Container)
      |     |     |     |     |
      |     |     |     |     +-- Bosch Drill (Item)
      |     |     |     |     +-- Bosch Batteries (Item)
      |     |     |     |
      |     |     |     +-- Box 002 (Container)
      |     |     |
      |     |     +-- Workbench (Container)
      |     |
      |     +-- Office (Container)
      |     |
      |     +-- Living Room (Container)
      |
      +-- Apartment Spain (Container)
      |     |
      |     +-- Kitchen (Container)
      |     +-- Living Room (Container)
      |
      +-- Car (Container)
            |
            +-- Glove Compartment (Container)
            +-- Trunk (Container)

### 2.3 Multiple root containers

The inventory supports multiple independent root containers.

Examples:

- House Belgium.
- Apartment Spain.
- Car.
- Storage Unit.
- Garden.
- Workshop.

A root container has no parent.

This means the application can manage all physical possessions, regardless of where they are located.

### 2.4 Container properties

Containers have additional properties.

`container_type`:

- Property.
- Room.
- Building.
- Shelf.
- Cabinet.
- Drawer.
- Storage Box.
- Toolbox.
- Vehicle.
- Custom types.

`mobility`:

- Fixed.
- Movable.
- Transportable.

Moving a container always moves its entire subtree, regardless of its mobility setting.

### 2.5 Unified Entity properties

Containers and Items share a common set of properties.

| Property | Container | Item |
|---|---|---|
| Permanent ID | Yes | Yes |
| Name | Yes | Yes |
| Description | Yes | Yes |
| Parent ID | Yes, optional for roots | Yes |
| Tags | Yes | Yes |
| Category | Yes | Yes |
| Photographs | Yes | Yes |
| Purchase price | Yes | Yes |
| Manufacturer | Yes | Yes |
| Model | Yes | Yes |
| Documents | Yes | Yes |
| Custom fields | Yes | Yes |
| QR code | Yes | Yes |
| Children | Yes | No |

A toolbox, for example, is a Container with all the properties of an ordinary inventory item.

## 3. Permanent identity and locator

Every entity receives a permanent, globally unique ID.

Example:

    01JXYZ12345

The ID never changes.

The locator is a calculated property based on the parent hierarchy.

Example:

    House Belgium
      → Garage
        → Shelving Unit A
          → Box 001

An item inside Box 001 has the locator:

    House Belgium → Garage → Shelving Unit A → Box 001

Design rules:

1. Every entity has exactly one parent, except root containers.
2. Only containers can have children.
3. Moving an item changes its parent_id.
4. Moving a container moves its entire subtree.
5. The locator is calculated dynamically.
6. Permanent IDs never change.
7. QR codes never need to be regenerated when an entity moves within its repository.

We store parent relationships rather than duplicating the complete locator in every Markdown document.

## 4. Git repository as the database

The Git repository is the authoritative source of inventory data.

The application supports both public and private GitHub repositories.

The repository contains:

- Markdown entity documents.
- Photographs.
- Supporting documents.
- Generated inventory indexes.
- Category and tag information.
- Entity relationships.

### 4.1 Repository structure

Entity documents use permanent ID-based paths.

Example:

    inventory/
      entities/
        01JXYZ12345/
          entity.md
          qr.png
          photos/
            front.webp
            label.webp
          documents/
            manual.pdf
            purchase-invoice.pdf

        01JXYZ12346/
          entity.md
          qr.png
          photos/
            front.webp

        01JXYZ12347/
          entity.md
          qr.png

      indexes/
        containers.md
        items.md
        categories.md
        tags.md

      README.md

Every entity has its own directory.

The physical hierarchy is represented by parent-child relationships in Markdown metadata, not by mutable directory paths.

This ensures that moving an item never changes its Markdown path.

### 4.2 Public and private repositories

The application must support both repository visibility types.

Public repository:

- Anyone can access Markdown documents.
- QR codes open documents without authentication.
- No GitHub account is required for reading.
- Photographs and supporting documents are publicly accessible.

Private repository:

- QR codes point directly to GitHub Markdown documents.
- GitHub requests authentication when necessary.
- The reader must have permission to access the repository.
- GitHub manages authentication and access permissions.
- WIMS does not implement its own reader authentication.

| Feature | Public repository | Private repository |
|---|---|---|
| Direct QR URL | Yes | Yes |
| Opens in GitHub | Yes | Yes |
| GitHub account required | No | Yes, when not already authenticated |
| Repository permissions | Not required | Required |
| WIMS authentication required | No | No |
| Custom QR authentication server | No | No |

A QR code is an address, not an access credential.

It never contains passwords, access tokens or authentication information.

### 4.3 Repository configuration

Repository information is configured through `.env`.

Example:

    # Repository configuration
    GITHUB_REPO_OWNER=myaccount
    GITHUB_REPO_NAME=inventory-private
    GITHUB_REPO_BRANCH=main

    # Repository visibility
    INVENTORY_VISIBILITY=private

    # Repository locations
    GIT_REMOTE_URL=https://github.com/myaccount/inventory-private.git
    GITHUB_REPO_WEB_URL=https://github.com/myaccount/inventory-private

    # Inventory directory
    PUBLIC_INVENTORY_ROOT=inventory

    # Local clone
    GIT_LOCAL_PATH=/data/inventory

    # QR destination
    QR_TARGET_MODE=github

The application automatically constructs the GitHub URL from this configuration.

`INVENTORY_VISIBILITY` describes the expected repository visibility. It does not control GitHub permissions.

The application should validate the configured repository and warn if the expected visibility does not match the actual repository.

The `.env` file must never be committed to Git.

We provide a `.env.example` containing configuration placeholders.

### 4.4 Multiple inventory repositories

The architecture should support multiple inventory repositories.

Examples:

| Repository | Visibility | Contents |
|---|---|---|
| inventory-home | Private | Household equipment |
| inventory-collectibles | Private | Collectibles |
| inventory-public | Public | Objects intentionally shared publicly |
| inventory-electronics | Private | Electronics and technical equipment |

For the initial release, one active repository per application instance is sufficient.

The architecture should allow multiple repository configurations to be introduced later.

Each entity belongs to one repository.

Moving an entity to another repository changes its GitHub URL and therefore requires a new QR code.

### 4.5 Privacy and security

Everything committed to a public repository must be considered publicly accessible.

This includes:

- Entity descriptions.
- Photographs.
- Documents.
- Purchase prices.
- Serial numbers.
- Physical organisation information.
- Container contents.

The application should warn when adding sensitive information to a public inventory.

Sensitive personal documents and credentials must never be published.

Private repositories are recommended for detailed household inventories containing information that should not be publicly accessible.

## 5. Entity Markdown format

Every entity uses a consistent Markdown format with YAML front matter.

Example Item:

    ---
    id: "01JXYZ12345"
    type: item

    name: Bosch Professional Drill
    parent_id: "01JXYZ12344"

    category: Power Tools

    tags:
      - bosch
      - power-tools
      - cordless

    manufacturer: Bosch
    model: GSB 18V-55
    serial_number: "123456789"

    purchase:
      date: 2024-06-15
      price: 179.99
      currency: EUR

    condition: good

    warranty:
      expiry_date: 2027-06-15

    created: 2026-12-18
    updated: 2026-12-18
    ---

    # Bosch Professional Drill

    ## Description

    Bosch cordless professional drill.

    ## Location

    House Belgium → Garage → Shelving Unit A → Box 001

    ## Photos

    ![Front view](photos/front.webp)

    ![Product label](photos/label.webp)

    ## Documents

    - [Manual](documents/manual.pdf)
    - [Purchase invoice](documents/purchase-invoice.pdf)

    ## Notes

    Purchased for home renovation.

    ## QR Code

    ![QR Code](qr.png)

Example Container:

    ---
    id: "01JXYZ12344"
    type: container

    name: Box 001
    parent_id: "01JXYZ12343"

    container_type: storage_box
    mobility: movable

    category: Power Tools

    tags:
      - tools
      - garage
      - storage

    manufacturer: Stanley

    created: 2026-12-18
    updated: 2026-12-18
    ---

    # Box 001

    ## Description

    Storage box for power tools.

    ## Location

    House Belgium → Garage → Shelving Unit A

    ## Contents

    - [Bosch Professional Drill](../01JXYZ12345/entity.md)
    - [Bosch Batteries](../01JXYZ12346/entity.md)

    ## Photos

    ![Box](photos/front.webp)

    ## QR Code

    ![QR Code](qr.png)

The backend generates and maintains these Markdown documents.

The documents must also be readable and useful directly through GitHub.

Relative Markdown links will be used for photographs, documents and relationships between entities.

## 6. Public GitHub URLs and QR codes

QR codes point directly to GitHub Markdown documents.

They do NOT point to the Python application.

### 6.1 URL construction

The URL follows this format:

    https://github.com/{owner}/{repository}/blob/{branch}/{inventory_root}/entities/{entity_id}/entity.md

Example:

    https://github.com/myaccount/inventory-private/blob/main/inventory/entities/01JXYZ12345/entity.md

The complete URL is encoded in the QR code.

The QR generator works identically for public and private repositories.

### 6.2 Reading a QR code

The workflow:

    Physical Object
          |
          v
       QR Code
          |
          v
    Smartphone Camera
          |
          v
    Direct GitHub URL
          |
          v
    GitHub Authentication
          |
          v
    Repository Permission Check
          |
          v
    GitHub Markdown Viewer
          |
          v
    Item Information

For public repositories, authentication is normally skipped.

For private repositories, GitHub handles authentication and access permissions.

WIMS does not participate in this process.

### 6.3 Container QR codes

Scanning a container opens its Markdown document.

The page displays:

- Container description.
- Current locator.
- Photographs.
- Tags.
- Attributes.
- Complete list of children.
- Links to individual items and nested containers.
- Its own QR code.

This creates a navigable inventory through GitHub.

### 6.4 Permanent QR codes

QR codes remain valid when objects are moved within the same repository.

This is achieved through:

- Permanent entity IDs.
- ID-based directory names.
- Immutable Markdown document paths.
- Dynamically calculated locators.

Changing the repository owner, repository name, branch or inventory root can invalidate existing QR URLs.

Moving an entity to another repository requires a new QR code.

### 6.5 QR label generation

Support:

- QR codes for items.
- QR codes for containers.
- Single-label printing.
- Bulk printing.
- A4 label sheets.
- Custom label dimensions.
- PDF and PNG output.
- Labels containing QR, name, ID, category and locator.

A visual label designer will be implemented in a later phase.

## 7. Features inspired by HomeBox

### 7.1 Organisation

- Unlimited nested containers.
- Multiple root containers.
- Items can be moved between containers.
- Breadcrumb navigation.
- Complete locator on every entity page.
- Container contents overview.
- Entity counts.
- Configurable container types.

### 7.2 Tags and categories

Flexible tagging:

    #electronics
    #networking
    #cables
    #tools
    #kitchen
    #spare-parts
    #warranty

An entity can have multiple tags.

Categories provide structured classification, while tags provide flexible organisation.

### 7.3 Custom fields and templates

Different categories need different properties.

Electronics:
- Manufacturer.
- Model.
- Serial number.
- MAC address.
- IP address.
- Power consumption.

Tools:
- Manufacturer.
- Model.
- Battery platform.
- Voltage.
- Purchase date.

Furniture:
- Manufacturer.
- Dimensions.
- Material.
- Colour.

Users can create reusable templates.

Creating a new entity from a template automatically provides the relevant fields.

### 7.4 Purchase and financial information

Track:

- Purchase price.
- Purchase date.
- Supplier.
- Current estimated value.
- Invoice.
- Warranty expiry.
- Replacement value.

Calculate the estimated total value of a room, container or complete inventory.

### 7.5 Documents and photographs

Each entity supports:

- Photographs.
- Purchase invoices.
- Manuals.
- Warranty certificates.
- Technical specifications.
- Related URLs.

Files are stored alongside their associated entity.

### 7.6 Maintenance

Track:

- Maintenance dates.
- Service history.
- Maintenance costs.
- Battery replacements.
- Cleaning.
- Filter replacements.

Future functionality includes reminders.

### 7.7 Search

See Section 8.

### 7.8 QR label generation

See Section 6.

### 7.9 Inventory reports

Reports:

- Complete inventory.
- Contents of a container.
- Inventory by category.
- Inventory by tag.
- Total purchase value.
- Warranty overview.
- Maintenance overview.

Export formats:

- Markdown.
- CSV.
- JSON.
- PDF.

These exports are intended for reports and interoperability, not as the primary backup mechanism.

### 7.10 REST APIs

REST APIs are fundamental to the application architecture.

The backend exposes all inventory functionality through REST APIs.

The frontend consumes these APIs. It does not access the Git repository, filesystem or search database directly.

All authoritative inventory data and business logic reside in the backend.

The API provides:

- Entity management.
- Container management.
- Item management.
- Hierarchy navigation.
- Search and filtering.
- Tags and categories.
- Custom fields and templates.
- Photographs and document management.
- QR code generation.
- Inventory reporting.
- Git synchronisation.
- User authentication and authorisation.
- User and role management.
- Repository configuration.

All data displayed by the frontend is obtained through backend APIs.

All modifications are submitted to the backend through APIs.

The backend is responsible for:

1. Validating incoming requests.
2. Checking user permissions.
3. Applying business rules.
4. Creating or updating entity data.
5. Generating Markdown documents.
6. Managing photographs and attachments.
7. Generating QR codes and GitHub URLs.
8. Updating the search index.
9. Creating Git commits.
10. Synchronising with GitHub.

The frontend must never generate or modify authoritative Markdown files or write directly to Git or SQLite.

See Section 9 for the API-first architecture.

## 8. Search Capability — Where Is My Stuff?

Search is one of the most important features.

The primary purpose is to answer:

**Where is my stuff?**

### 8.1 Global search

A prominent search box accessible from every page.

Search covers:

- Entity name.
- Description.
- Markdown content.
- Tags.
- Category.
- Manufacturer.
- Model.
- Serial number.
- Custom fields.
- Notes.
- Current locator.
- Document filenames.
- External references.

Search results display:

- Entity name.
- Thumbnail photograph.
- Entity type.
- Category.
- Tags.
- Current locator.
- Parent container.
- Relevant matching text.

Example:

Searching for Bosch:

    Bosch Professional Drill
    House Belgium → Garage → Shel

## Docker
The full app can run in a docker container. We will add docker/docker-compose.yml to build/run the container

## Documentation
the docs/ directory is used to document certain concepts, architecture, overall flow of the app

## Testing
We will use tests/pytests for backend pytests
We will use tests/UI for playwright UI tests
We will have CI on github running all our tests before checkin
I added scripts/run_tests.py which is just an example from another project. Adjust run_tests.py for our project running backend and ui tests

## source code
Source code goes in different modules under src/<module>

## .venv environment
We run our python under a .venv environment.
.venv/bin/python run.py will start the app

## README.md
Add a description of the project to README.md. Give an overview of the high-level directories. Give commands how to run the app locally and in docker
