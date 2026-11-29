# State: 
{
  "smt": {
    "idShort": "SizingOfPowerDriveTrains",
    "version": "1.0"
  },
  "path": "SizingOfPowerDriveTrains.TransformationMechanism",
  "collection": {
    "idShort": "TransformationMechanism",
    "modelType": "SubmodelElementCollection",
    "description": "Mechanism transforming the motor movement into the load movement",
    "cardinality": "One"
  },
  "children": [
    {
      "idShort": "Gearbox",
      "modelType": "SubmodelElementCollection",
      "cardinality": "ZeroToOne",
      "description": "Gearbox parameters"
    },
    {
      "idShort": "BeltDrive",
      "modelType": "SubmodelElementCollection",
      "cardinality": "ZeroToOne",
      "description": "Belt drive parameters"
    },
    {
      "idShort": "Spindle",
      "modelType": "SubmodelElementCollection",
      "cardinality": "ZeroToOne",
      "description": "Spindle parameters"
    },
    {
      "idShort": "RackAndPinion",
      "modelType": "SubmodelElementCollection",
      "cardinality": "ZeroToOne",
      "description": "Rack and pinion parameters"
    }
  ],
  "guideline_note": "IDTA guideline: a choice of valid values should be modeled with SMT/AllowedValue or an IEC 61360 value list, not as a collection of optional elements."
}

# Fragen

```json
{
    "childrenarealternatives": {
        "type": "noul",
        "instructions": "The collection path has the name collection.idShort, the description collection.description and the as children: children. Are the children mutually exclusive alternatives, i.e. is it intended that exactly only one of them is filled in an instance?",
        "criteria": {
        "true": "The children are alternatives because the description speaks of a singular content or hints that exactly one of them is expected to be filled in an instance.",
        "false": "The children can coexist, because description speaks of multiple contents and does allow that several or all of them may be filled in an instance."
        }
    },
    "childrensameconcept": {
        "type": "noul",
        "instructions": "Do all children represent repeated instances of the same concept, so that the collection is actually an aggregation that should be a SubmodelElementList?",
        "criteria": {
        "true": "All children are instances of one and the same concept; the collection is an aggregation.",
        "false": "The children represent different concepts or roles."
        }
    },
    "plurality": {
        "type": "choice",
        "instructions": "Is the concept named by element.idShort grammatically singular, plural, or uncountable (like 'Data', 'Information')?",
        "criteria": {
        "singular": "Names exactly one thing.",
        "plural": "Names several things.",
        "uncountable": "Mass noun without meaningful plural."
        }
    },
    "pluralityconceptdescription": {
        "type": "choice",
        "instructions": "Is the concept described by element.description inherently a single thing, a set of several things, or uncountable (like 'Data', 'Information')?",
        "criteria": {
        "singular": "The description refers to exactly one thing.",
        "plural": "The description refers to several things, a collection, or repeated items.",
        "uncountable": "Mass noun or aggregate without meaningful plural."
        }
    },
    "recommended_modeling": {
        "type": "choice",
        "instructions": "Given guideline_note, collection and children, which modeling would be the canonical one?",
        "criteria": {
        "keep": "The collection is modeled appropriately as is.",
        "enum_property": "Replace with a property whose allowed values are the child names (SMT/AllowedValue or IEC 61360 value list).",
        "list": "Replace with a SubmodelElementList of one template element.",
        "split": "The children belong to different concepts and should be separate collections."
        }
    }
}
```
