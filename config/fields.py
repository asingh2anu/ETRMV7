# config/fields.py

TEMPLATE_FIELDS = {
    "BOL": {
        "Top 10": [
            "ShippersBOLNo", "LoadDate", "Origin", "Destination",
            "ProductDetails", "UNNumber", "HazardClass",
            "ConsigneeNameAddress", "ShipperNameAddress", "PurchaseOrderNumber"
        ],
        "Top 30": [
            "CarrierName", "CarrierSCAC", "SealNumber", "ContainerNumber",
            "NetGallons", "GrossGallons", "BillTo", "Notes",
            "DriverName", "DriverLicense", "VehicleNumber", "BatchNumber",
            "Terminal", "ModeOfTransport", "InvoiceNumber", "ShippingDate",
            "ArrivalDate", "BillOfLadingDate", "UNHazmatCode", "FreightTerm",
            "Temperature", "Gravity", "DocumentRefNumber", "State",
            "DestinationState", "OriginState", "TaxInfo", "Country", "CommodityCode", "HazmatInformation"
        ]
    },
    "Terminal": {
        "Top 10": [
            "TerminalID", "LoadDate", "ProductName", "NetGallons",
            "GrossGallons", "Temperature", "Gravity", "CarrierName",
            "DriverName", "BOLNumber"
        ],
        "Top 30": [
            "SealNumber", "ContainerNumber", "VehicleNumber", "ShipperNameAddress",
            "ConsigneeNameAddress", "InvoiceNumber", "State", "ModeOfTransport",
            "HazmatInformation", "UNNumber", "HazardClass", "ShippingDate",
            "ArrivalDate", "Country", "TaxInfo", "Notes",
            "BillTo", "BatchNumber", "DocumentRefNumber", "PurchaseOrderNumber",
            "TerminalName", "City", "ZipCode", "CommodityCode",
            "FreightTerm", "Origin", "Destination", "UNHazmatCode",
            "DriverLicense", "CarrierSCAC"
        ]
    }
}
