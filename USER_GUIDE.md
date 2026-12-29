# Crime Analysis Workbench User Guide

## Purpose

This synthetic prototype helps crime analysts review the distribution of incidents,
charts, and exploratory concentration patterns. It is not a predictive or
emergency-response system.

## Sign in

Select **Sign in** and use an authorized ArcGIS Online account. Protected portal
items and hosted output publishing require the account's privileges. Select
**Sign out** to clear app credentials. This may not end a separate ArcGIS browser
session.

## Filter incidents

- The app begins with a 14-day date window.
- Change start and end dates to adjust the scope.
- Choose a crime type or enter text from offense, M.O., weapon, location, or district fields.
- Select **Apply filters**. Use **Reset to 14 days** to restore defaults.

## Map views

- **Points** shows an incident symbol for each record.
- **Heat** shows relative concentration.
- **Clusters** is a reserved view label for grid concentration review.
- Select a symbol to open incident attributes.

## Review patterns

The panels report the most frequent crime type, highest district count, and the
most populated grid concentration. These are descriptive summaries of the selected
records, not causation claims or forecasts.

## Export

Select **Export PDF report**. The browser print dialog can save or print the report.
The report identifies the date scope, incident count, detected summaries, and caution
about synthetic/exploratory use.

## Load a portal layer

Sign in, enter a hosted feature item ID, and select **Load portal layer**. Private
items require access through the signed-in account.

## Publish synthetic data

Sign in and select **Publish synthetic layer**. The app creates a private hosted
feature service owned by the signed-in account. Organization sharing is not enabled
automatically in the prototype. Check ArcGIS storage and credit policies before
publishing.
