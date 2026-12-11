#!/usr/bin/env python3
"""Read-only AVB and rollback admission report from exact PJZ110 .202 receipts."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

PINS = {
    "stock":"a7a53700fac980ea8a32e0c9d887e632d04f6a5e16061e2da9f1de858b438412",
    "cohort":"10433e7385c01f8ddc1ff9dab730ec0e3fb73272b2a3b5ed60fed7e4fdc34444",
    "next":"0a5cb7495cfe35e208fe6ec79b7cf26aa701433b022f33dcb88833794fb58e0c",
    "ota":"d127425111f5825d269ae2cc3eefe3bb43e89d2456e80d23a7d00a362ef09eaf",
}
TARGET = "PJZ110_17.0.1.202(CN01)"
OWNER = {"boot":"boot", "dtbo":"dtbo", "init_boot":"vbmeta",
         "vendor_boot":"vbmeta", "system_dlkm":"vbmeta", "vendor_dlkm":"vbmeta"}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def measured_stock(stock, ota):
    require(stock["build"] == ota["build"] == TARGET and stock["fingerprint"] == ota["fingerprint"],
            "firmware or device fingerprint disagreement")
    desc = stock["content_descriptor_verified"]
    require(desc == OWNER, "unexpected stock content-descriptor map")
    avb = stock["embedded_avb"]
    root = avb["vbmeta"]
    require(root["flags"] == 0 and root["signature_self_consistent"] is True and
            ota["vendor_trust_verified"] is False and ota["independent_avb_key_anchor"] is False,
            "stock verification scope disagreement")
    signed = {}
    for name in ("boot","dtbo","vbmeta_system","vbmeta_vendor"):
        a, child = avb[name], root["chain_descriptors"][name]
        require(a["signature_self_consistent"] is True and a["flags"] == 0 and
                a["same_key_as_parent_descriptor"] is True and a["key_sha256"] == child["key_sha256"],
                "stock descendant signature or key scope disagreement: "+name)
        signed[name] = {"stock_rollback_index_location":child["rollback_index_location"],
                        "stock_child_matches_parent_key":True}
    recovery = root["chain_descriptors"]["recovery"]
    require("recovery" not in stock["selected_partitions"], "re-scope for new recovery bytes")
    return {"descriptor_owners":OWNER,"validated_chain_entries":signed,
            "recovery_is_declared_but_image_not_examined":True,
            "recovery_rollback_index_location":recovery["rollback_index_location"],
            "independent_device_key_anchor_verified":False,"active_device_slot_verified":False,
            "stock_image_receipts":stock["selected_partitions"]}


def gate(stock, ota, cohort, nxt):
    firmware=measured_stock(stock,ota)
    require(cohort["offline_exact_root_closure_passed"] is True and
            cohort["flashable"] is False and nxt["stock_target"] == TARGET and
            nxt["run"] == 48647520532 and nxt["flashable"] is False and
            nxt["embedded_cert"]["oem_or_device_trust_verified"] is False,
            "candidate evidence or signature scope mismatch")
    stock_boot=firmware["stock_image_receipts"]["boot"]["sha256"]
    in_scope=sorted(nxt["images"])
    require(in_scope == ["boot-full.img","boot.img"] and
            all(nxt["images"][f]["sha256"] != stock_boot for f in in_scope),
            "candidate boot identities unexpected")
    return {
        "target":TARGET,"stock":firmware,
        "charon66":{"source":cohort["source"],"control":cohort["control"],"run":48677768400,
            "candidate_image_is_not_a_boot_partition_image":True,
            "replacement_cohort_is_not_a_system_dlkm_partition_image":True,
            "boot_only_with_existing_stock_system_dlkm_admitted":False,
            "hypothetical_changed_partition_scope_if_using_matched_system_dlkm":["boot","system_dlkm"],
            "stock_descriptor_owners_affected":["boot","vbmeta"],
            "candidate_avb_chain_to_device_key_verified":False},
        "charon_next":{"source_and_control":nxt["candidate_control"],"run":nxt["run"],
            "actual_boot_candidate_hashes":{f:nxt["images"][f]["sha256"] for f in in_scope},
            "candidate_boot_bytes_equal_stock":False,
            "stock_boot_chain_credential_is_not_a_candidate_module_certificate":True,
            "candidate_avb_chain_to_device_key_verified":False},
        "rollback":{"verify_exact_stock_images_for_every_partition_a_plan_would_change":True,
            "same_firmware_stock_partitions_for_66_pair":["boot","system_dlkm"],
            "keep_matching_firmware_root_vbmeta_receipt_for_system_dlkm":True,
            "rollback_index_location_is_not_device_stored_rollback_value":True,
            "recovery_and_live_slot_not_attested":True,"restore_files_available_to_user_verified":False},
        "device_action_requested":False,"flashable":False,
    }


def read(p,pin):
    with p.open("rb") as stream:
        data=stream.read(256*1024+1)
    require(len(data)<=256*1024 and sha256(data).hexdigest()==pin,"wrong receipt: "+p.name)
    return json.loads(data)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in PINS:
        p.add_argument("--"+k,required=True,type=Path)
    a=p.parse_args()
    try:
        receipts={k:read(getattr(a,k),pin) for k,pin in PINS.items()}
        report=gate(receipts["stock"],receipts["ota"],receipts["cohort"],receipts["next"])
    except (ValueError, OSError,KeyError,TypeError,IndexError) as e:
        p.exit(2,"Rejected AVB receipt: "+str(e)+"\n")
    print(json.dumps(report,indent=2,sort_keys=True))
    # Success is receipt/verification analysis, never admission to flash.
    return 0


if __name__=="__main__":
    raise SystemExit(main())
