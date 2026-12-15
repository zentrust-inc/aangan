# Plan: an HMIS file DHIS2 can import (R8f, not built)

Status: plan only, 15 Dec 2026. Nothing here is built. **Parked (maintainer, 15 Dec 2026): we contact no government
officials, IHIMS included, until the product is ready.** The plan waits until then. Sending anything off the clinic PC stays a stop-and-ask
(AGENTS.md, section 6R). This plan keeps Aangan sending nothing: it writes a file on the clinic PC, and a person
uploads it into DHIS2 themselves.

## What the facility gets

On Reports › HMIS monthly sheet, after **Make the HMIS sheet**, a button **Save the DHIS2 import file**. It writes one
file for that month and form (HMIS 9.3, 9.4 or 9.5) into the clinic's folder. The facility's HMIS focal person opens
DHIS2 (hmis.gov.np), goes to the Import/Export app, imports the file as a dry run first, reads the report, and then
imports it for real. The numbers are the same ones the sheet shows.

## The format

DHIS2 imports aggregate data as a *data value set* (`/api/dataValueSets`, and the Import/Export app's Data import).
It accepts JSON, CSV, XML and ADX. Aangan will write JSON, and CSV beside it for people who check in a spreadsheet:

```json
{
  "dataSet": "<data set UID of HMIS 9.x>",
  "period": "<the month, as the Nepal instance names it>",
  "orgUnit": "<the facility's organisation unit UID>",
  "dataValues": [
    { "dataElement": "<UID>", "categoryOptionCombo": "<UID for age group × sex>", "value": "3" }
  ]
}
```

```
dataelement,period,orgunit,catoptcombo,attroptcombo,value
```

## What we need first (none of it may be guessed)

1. **The data set metadata for HMIS 9.3, 9.4 and 9.5 (2082/83)** from IHIMS (DoHS Management Division): the data set
   UIDs, the data element UID of every row we fill (page 1 tables, every section 18 and 18a row), and the category
   option combo UIDs for each age group × sex. Only someone with a DHIS2 account can export this, or IHIMS can share it.
   **Not requested now:** no contact with government officials before the product is ready. Nothing is built from
   guessed UIDs in the meantime.
2. **The facility's organisation unit** in DHIS2 (its UID, or its code if the instance accepts codes) and its NHFR
   health facility code. The clinic enters it once, as a setting, like `facility_code` today.
3. **How the Nepal instance names a month.** The instance runs on the Nepali calendar; a monthly period may be written
   as the BS year and month (for example `208308` for Mangsir 2083) or by the Gregorian convention. We confirm it with
   one dry-run import on the real instance before any clinic relies on the file.

## How it is built, once 1-3 are in hand

1. `register/dictionary/hmis_dhis2_map.csv`: one line per cell the sheet fills — form, table, row (the form's serial
   number or age group), sex → data element UID and category option combo UID, with the metadata export's date and
   version in its header. Written by a tool from the metadata export, never by hand.
2. `hmis.dhis2(con, year, month, form)` builds the data value set from `hmis.month()` and the map. It leaves out, and
   lists on screen, every count it cannot place:
   - visits with sex Other or not recorded (the form has Female and Male only);
   - codes whose form row is shared with another row (CA40 Pneumonia / Severe pneumonia), until the clinic chooses
     the row once for that code (a setting, kept and audited);
   - codes not on the form's list, and health problems without an ICD-11 code;
   - cells the map does not have.
   Zero counts are written as zero only where DHIS2 expects them (to be confirmed from the metadata); empty otherwise.
3. The file is written only to the clinic PC; the download is audited like the FHIR export. No network call.
4. Tests: a golden file for a made-up month on each form; every value in the file equals the sheet's; no names,
   dates of birth or free text in the file; a map line with an unknown row fails the test; the CSV and JSON agree.

## What is likely and what could break

- **Likely:** the format is stable and the Import/Export app's dry run catches wrong UIDs before anything is saved.
- **Could break:** without the metadata export there is nothing to map to; that is the one real blocker, and it waits
  until the product is ready.
- **Could break:** the period name under the Nepali calendar; one dry run on the real instance settles it.
- **Could break:** a facility that also types the same month by hand would double-enter. The import's strategy
  (create and update) replaces values for the same cells; the help page will say to use one way per month.
- **Later, stop-and-ask:** sending the data value set straight to DHIS2 from the PC (an API call with the facility's
  DHIS2 account). That changes what leaves the clinic PC, so it is the maintainer's decision, like R5b.
