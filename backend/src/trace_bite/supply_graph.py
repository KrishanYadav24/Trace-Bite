"""NetworkX projection. Delivered stock and candidate use remain distinct."""

import networkx as nx


class SupplyGraph:
    def __init__(self):
        self.graph = nx.MultiDiGraph()

    def node(self, kind, identifier, label, **attributes):
        key = f"{kind}:{identifier}"
        self.graph.add_node(key, id=key, kind=kind, label=label, **attributes)
        return key

    def edge(self, source, target, relation, state, **properties):
        key = f"{source}>{relation}>{target}"
        self.graph.add_edge(source, target, key=key, id=key, source=source, target=target,
                            relation=relation, state=state, **properties)

    def delivery_path(self, delivery):
        supplier = self.node("supplier", delivery["supplier_id"], delivery["supplier"])
        occurrence = self.node("delivery", delivery["id"], "Delivery " + delivery["date"].date().isoformat(),
                               revision_id=delivery["id"], delivered_at=delivery["date"])
        if delivery["batch_id"]:
            lot = self.node("batch", delivery["batch_id"], delivery["batch"])
            self.edge(supplier, lot, "recorded_batch_supplier", "documented")
            self.edge(lot, occurrence, "recorded_in_delivery", "documented")
        else:
            self.edge(supplier, occurrence, "recorded_supplier_missing_batch", "incomplete")
        return occurrence

    def from_snapshot(self, snapshot, exposures=None):
        selected = snapshot.exposures if exposures is None else exposures
        representative = {case: key for key, values in snapshot.groups.items() for case in values}
        selected_groups = {representative[case] for item in selected for case in item["case_ids"]}
        for key, members in snapshot.groups.items():
            if exposures is None or key in selected_groups:
                self.node("individual", key, "Case " + key[:8], case_ids=members)
        for item in selected:
            exposure = self.node("exposure", item["id"], item["food"]["raw"] or "Reported exposure",
                                 exposure_start=item["timing"]["start"], exposure_end=item["timing"]["end"])
            version = item["evidence_version_id"]
            evidence = self.node("evidence", version, "Exposure evidence", evidence_version_id=version)
            self.edge(evidence, exposure, "reports_event", "reported", evidence_version_id=version)
            for case in item["case_ids"]:
                self.edge(exposure, "individual:" + representative[case], "reported_by", "reported", evidence_version_id=version)
            branch = item["branch_details"]
            if branch:
                parent = self.node("restaurant", branch["restaurant_id"], branch["restaurant_name"])
                site = self.node("branch", branch["id"], branch["name"])
                self.edge(parent, site, "operates_branch", "documented")
                self.edge(site, exposure, "reported_location", "reported", evidence_version_id=version)
            if not item["food"]["id"]:
                continue
            # Meal-scoped nodes keep an earlier delivery from reaching unrelated recipes through a shared ingredient.
            food = self.node("food", item["id"], item["food"]["raw"] or "Menu item", food_item_id=item["food"]["id"])
            self.edge(food, exposure, "reported_food", "reported", evidence_version_id=version)
            for recipe in item["recipes"]:
                record = self.node("recipe_version", item["id"] + ":" + recipe["id"],
                                   "Recipe revision " + str(recipe["revision"]), registry_revision_id=recipe["id"])
                self.edge(record, food, "dated_recipe", "documented" if len(item["recipes"]) == 1 else "candidate")
                for ingredient in recipe["ingredients"]:
                    component = self.node("ingredient", item["id"] + ":" + recipe["id"] + ":" + ingredient["id"],
                                          ingredient["name"]["raw"], ingredient_id=ingredient["id"])
                    self.edge(component, record, "recipe_component", "documented")
                    for supplier in ingredient["supplier_links"]:
                        parent = self.node("supplier", supplier["supplier_id"], supplier["supplier"])
                        self.edge(parent, component, "dated_supplier_association", "candidate", registry_revision_id=supplier["id"])
                    for delivery in ingredient["deliveries"]:
                        occurrence = self.delivery_path(delivery)
                        self.edge(occurrence, component, "possible_ingredient_use", "candidate",
                                  delivery_revision_id=delivery["id"], evidence_version_id=version)
        for item in snapshot.lab_results if exposures is None else ():
            evidence_id = item["evidence_version_id"]
            evidence = self.node("evidence", evidence_id, "Laboratory evidence", evidence_version_id=evidence_id)
            sample = self.node("sample", item["sample_id"], item["label"], sample_type=item["sample_type"])
            self.edge(evidence, sample, "reports_sample_result", "reported", evidence_version_id=evidence_id)
            if item["batch_id"]:
                batch = "batch:" + item["batch_id"]
                if batch not in self.graph:
                    batch = self.node("batch", item["batch_id"], "Referenced batch")
                self.edge(sample, batch, "sample_batch_reference", "documented", evidence_version_id=evidence_id)
            if item["case_id"] in representative:
                self.edge(sample, "individual:" + representative[item["case_id"]], "sample_case_reference", "documented",
                          evidence_version_id=evidence_id)
        return self

    def add_forward(self, result):
        self.node("batch", result["id"], result["label"])
        for entry in result["recipients"]:
            branch = entry["branch"]
            delivery = self.delivery_path(entry["delivery"])
            recipient = self.node("delivery_recipient", entry["delivery"]["id"] + ":" + branch["id"],
                                  branch["name"], branch_id=branch["id"], restaurant_id=branch["restaurant_id"])
            self.edge(delivery, recipient, "recorded_recipient", "historical" if entry["historical_revision"] else "documented")
            for food in entry["potential_foods_at_delivery"]:
                menu = self.node("potential_food", recipient + ":" + food["id"], food["name"],
                                 food_item_id=food["id"], recipe_id=food["recipe_id"])
                self.edge(recipient, menu, "potential_menu_association", "candidate")

    def view(self, seed=None, *, direction="backward", limit=250):
        graph = self.graph
        paths = []
        if seed is None:
            ids = list(graph.nodes)[:limit]
            total = len(graph)
        else:
            paths_by_node = nx.single_source_shortest_path(graph.reverse(copy=False) if direction == "backward" else graph,
                                                          seed, cutoff=12)
            ids = list(paths_by_node)[:limit]
            total = len(paths_by_node)
            for target in ids[1:]:
                path = paths_by_node[target]
                if direction == "backward":
                    path = list(reversed(path))
                edge_ids = [sorted(graph[a][b])[0] for a, b in zip(path, path[1:])]
                paths.append({"nodes": path, "edges": edge_ids, "status": "candidate_path"})
        subgraph = graph.subgraph(ids)
        return {"nodes": [subgraph.nodes[key] for key in ids],
                "edges": [data for _, _, data in subgraph.edges(data=True)], "paths": paths,
                "truncated": total > limit, "max_trace_hops": 12,
                "interpretation": "Delivery and recipe associations do not verify consumption of a batch."}


def possible_pathways(snapshot, detections):
    """Return investigation alternatives without ranking sources or proposing exposure mechanisms."""
    branches = sorted({meal["branch"]["id"] for meal in snapshot.exposures if meal["branch"]["id"]})
    observed = {pattern["kind"] for cluster in detections["clusters"] for pattern in cluster["patterns"]}
    return [
        {"type": key, "status": "for_review", "basis": message}
        for key, message in (
            ("ingredient", "Compare ingredient overlap across dated recipes and the candidate meals."),
            ("supplier", "Review common supplier or batch links." if observed & {"batch", "supplier"}
             else "No shared supplier or batch signal was identified in the candidate groups."),
            ("preparation", f"Consider relevant approved inspection records for {len(branches)} attributed branches."),
            ("storage", "Check available records for the implicated dates before drawing an inference."),
            ("cross_contamination", "Review separately from a shared incoming ingredient hypothesis."),
            ("water", "Compare attributed exposure and environmental evidence."),
            ("food_handler", "Consider authorized inspection and review evidence."),
            ("unrelated_or_unknown", "Assess unrelated illness and unresolved evidence alongside each foodborne candidate."),
        )
    ]
