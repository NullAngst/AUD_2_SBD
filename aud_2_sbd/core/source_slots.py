"""Matrix source slots: types, master, confirm state, and the alignment order rules."""
from aud_2_sbd import constants
from aud_2_sbd.core import project_store

LAYER_DEFAULT_BY_TYPE = {"AUD": True, "SBD": False, "Video": True, "Other": False}   # camera audio is an audience source


def add_slot(project, source_type="AUD"):
    next_id = max((s["id"] for s in project["sources"]), default=0) + 1
    src = project_store.new_source(next_id, source_type)
    src["confirmed"] = False
    src["layer"]["enabled"] = LAYER_DEFAULT_BY_TYPE.get(source_type, False)
    project["sources"].append(src)
    return src


TYPE_OF_LABEL = (("AUD-BOARD", "AUD"), ("AUD", "AUD"), ("SBD", "SBD"), ("SOUNDBOARD", "SBD"), ("PRO", "SBD"), ("FM", "SBD"),
                 ("IEM", "SBD"), ("IN-EAR", "SBD"), ("VIDEO", "Video"))


def type_of_label(label):
    """The type the blend rules use for a free-text label: SBD, AUD, Video or Other."""
    text = str(label or "").upper().strip()
    return next((t for start, t in TYPE_OF_LABEL if text.startswith(start)), "Other")


def set_label(source, label):
    """Free text for the report; the type follows it, and with a new type the layer's default."""
    source["label"] = str(label).strip()
    kind = type_of_label(label)
    if kind != source.get("type"):
        set_type(source, kind)


def set_type(source, source_type):
    if source_type not in constants.SOURCE_TYPES:
        raise ValueError(source_type)
    source["type"] = source_type
    source["layer"]["enabled"] = LAYER_DEFAULT_BY_TYPE.get(source_type, False)


def sbd_swap_suggestion(project):
    """Slot id of an SBD that is not Source 1 while Source 1 is not an SBD, else None."""
    if project["sources"] and project["sources"][0]["type"] == "SBD":
        return None
    for s in project["sources"][1:]:
        if s["type"] == "SBD":
            return s["id"]
    return None


def swap_with_master(project, source_id):
    srcs = project["sources"]
    k = next(i for i, s in enumerate(srcs) if s["id"] == source_id)
    srcs[0], srcs[k] = srcs[k], srcs[0]
    for i, s in enumerate(srcs, start=1):
        s["id"] = i
        s["confirmed"] = i == 1
        s["placements"], s["drift"] = [], {}


def next_to_align(project):
    """Sources line up one at a time: the first unconfirmed source after the master."""
    for s in project["sources"][1:]:
        if not s.get("confirmed"):
            return s
    return None


def can_align(project, source_id):
    for s in project["sources"][1:]:
        if s["id"] == source_id:
            return True
        if not s.get("confirmed"):
            return False
    return False


def reopen(project, source_id):
    """Reopen a confirmed source: every source after it is flagged for a re-check."""
    after = False
    for s in project["sources"]:
        if s["id"] == source_id:
            s["confirmed"] = False
            after = True
        elif after and s.get("confirmed"):
            s["confirmed"] = False
            s["needs_recheck"] = True


def adjusted_folder_name(source_type):
    return constants.ADJUSTED_SBD_DIR if source_type == "SBD" else constants.ADJUSTED_AUD_DIR
