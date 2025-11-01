"""
Service to clean and validate Metabase serialization archives before import.
"""

import logging
import os
import shutil
import tarfile
import tempfile
import yaml
from datetime import datetime
from typing import Any, Dict, Optional

from api.app.utils.metabase.constants import DATASET_REPLACEMENTS, MetabaseConstants
from api.app.utils.metabase_export_import_mappers import MetabaseExportImportMappers
from api.app.utils.settings import Settings


class MetabaseCleanService:
    """
    Service to clean and validate Metabase serialization archives before import.
    """

    def __init__(self):
        self.mappers = MetabaseExportImportMappers()
    
    def _validate_serialization_integrity(self, archive_path: str) -> Dict[str, Any]:
        """
        Validate the integrity of a Metabase serialization .tar.gz archive.
        """
         
        validation_result = {
            "is_valid": True,
            "errors": [],
            "warnings": [],
            "cards_count": 0,
            "dashboards_count": 0,
            "collections_count": 0,
            "missing_dependencies": []
        }
        
        temp_dir = tempfile.mkdtemp()
        
        try:
            # Extract archive for validation
            with tarfile.open(archive_path, "r:gz") as tar:
                tar.extractall(path=temp_dir)

            # Find content directory
            extracted_content = None
            for item in os.listdir(temp_dir):
                item_path = os.path.join(temp_dir, item)
                if os.path.isdir(item_path):
                    extracted_content = item_path
                    break
            
            if not extracted_content:
                validation_result["is_valid"] = False
                validation_result["errors"].append("Could not find extracted content directory")
                return validation_result

            # Validate basic structure
            cards_dir = os.path.join(extracted_content, "cards")
            dashboards_dir = os.path.join(extracted_content, "dashboards")
            collections_dir = os.path.join(extracted_content, "collections")

            # Count elements
            if os.path.exists(cards_dir):
                validation_result["cards_count"] = len([f for f in os.listdir(cards_dir) if f.endswith(".yaml")])
            
            if os.path.exists(dashboards_dir):
                validation_result["dashboards_count"] = len([f for f in os.listdir(dashboards_dir) if f.endswith(".yaml")])
            
            if os.path.exists(collections_dir):
                validation_result["collections_count"] = len([f for f in os.listdir(collections_dir) if f.endswith(".yaml")])

            # Validate dependencies
            available_cards = set()
            if os.path.exists(cards_dir):
                for filename in os.listdir(cards_dir):
                    if filename.endswith(".yaml"):
                        card_id = filename.replace(".yaml", "")
                        available_cards.add(card_id)

            # Check references in dashboards
            missing_refs = []
            if os.path.exists(dashboards_dir):
                for filename in os.listdir(dashboards_dir):
                    if not filename.endswith(".yaml"):
                        continue
                    
                    dashboard_path = os.path.join(dashboards_dir, filename)
                    try:
                        with open(dashboard_path, 'r', encoding='utf-8') as f:
                            dashboard_data = yaml.safe_load(f)
                        
                        if dashboard_data and 'dashcards' in dashboard_data:
                            for dashcard in dashboard_data['dashcards']:
                                card_id = dashcard.get('card_id')
                                if card_id and card_id not in available_cards:
                                    missing_refs.append({
                                        "type": "dashboard",
                                        "file": filename,
                                        "missing_card": card_id
                                    })
                    except Exception as e:
                        validation_result["warnings"].append(f"Could not validate dashboard {filename}: {e}")

            validation_result["missing_dependencies"] = missing_refs
            
            if missing_refs:
                validation_result["warnings"].append(f"Found {len(missing_refs)} missing Card references")

            logging.info(f"Validation completed: {validation_result['cards_count']} cards, "
                        f"{validation_result['dashboards_count']} dashboards, "
                        f"{validation_result['collections_count']} collections, "
                        f"{len(missing_refs)} missing dependencies")

        except Exception as e:
            validation_result["is_valid"] = False
            validation_result["errors"].append(f"Error during validation: {str(e)}")

        finally:
            # Clean up temporary directory
            try:
                shutil.rmtree(temp_dir)
            except Exception as e:
                logging.warning(f"Could not remove temporary directory {temp_dir}: {e}")

        return validation_result


    def _find_latest_archive_path(self) -> Optional[str]:
        """Find the most recent .tar.gz in logs/tmp and return its path or None."""
        try:
            base_dir = os.path.join(os.getcwd(), "logs", "tmp")
            if not os.path.isdir(base_dir):
                return None
            candidates = []
            for name in os.listdir(base_dir):
                if name.endswith(".tar.gz") and name.startswith("export-"):
                    full = os.path.join(base_dir, name)
                    try:
                        mtime = os.path.getmtime(full)
                        candidates.append((mtime, full))
                    except Exception:
                        continue
            if not candidates:
                return None
            candidates.sort(reverse=True)
            latest = candidates[0][1]
            logging.info(f"Using backup file for import: {latest}")
            return latest
        except Exception as e:
            logging.warning(f"Could not find backup file in logs/tmp: {e}")
            return None



    async def _cleanup_temp_files(self, temp_dir: str):
        """Clean up temporary files"""
        try:
            if temp_dir and os.path.exists(temp_dir):
                shutil.rmtree(temp_dir)
                logging.info(f"{MetabaseConstants.LOG_CLEANUP_TEMP}: {temp_dir}")
        except Exception as e:
            logging.warning(f"Error cleaning up temporary files: {e}")

    def _rewrite_serialization_archive(self, archive_path: str) -> None:
        """
        Opens a Metabase serialization .tar.gz archive, processes its contents to:
        and recompresses it.
        Replacements in dataset names to prepare for production:
        - "STAGING VA DEV" -> "Prod_Data"
        - "dev_data" -> "prod_data"
        - "dev_dashboards" -> "prod_dashboards"
        """

        logging.info("Processing serialization archive")
        
        temp_dir = tempfile.mkdtemp()

        # Extract archive
        try:
            with tarfile.open(archive_path, "r:gz") as tar:
                members = tar.getmembers()
                tar.extractall(path=temp_dir)
            logging.info(f"Archive extracted successfully, {len(members)} members")
        except Exception as e:
            logging.error(f"Error extracting archive: {e}")
            raise

        # Detect the original top-level directory of the export (Metabase creates one)
        top_level_dir: Optional[str] = None
        if members:
            first_name = members[0].name
            if "/" in first_name:
                top_level_dir = first_name.split("/")[0]
            else:
                top_level_dir = first_name

        # Helper function to apply replacements also in paths inside the tar
        def _replace_path_components(path_str: str) -> str:
            new_path = path_str
            for src, dst in DATASET_REPLACEMENTS:
                new_path = new_path.replace(src, dst)
            return new_path

        # Process extracted files
        walk_root = os.path.join(temp_dir, top_level_dir) if top_level_dir else temp_dir
        
        # Validate and fix dependencies
        try:
            logging.info("Starting dependency validation and correction...")
            self._validate_and_fix_dependencies(walk_root)
            logging.info("Dependency validation and correction completed")
        except Exception as e:
            logging.error(f"Critical error validating/fixing dependencies: {e}")
            raise

        # Ensure replacements also in export.log if it exists
        export_log_fs = os.path.join(walk_root, "export.log")
        if os.path.isfile(export_log_fs):
            try:
                with open(export_log_fs, "rb") as fh:
                    content = fh.read()
                text = content.decode("utf-8", errors="ignore")
                for src, dst in DATASET_REPLACEMENTS:
                    text = text.replace(src, dst)
                with open(export_log_fs, "wb") as fh:
                    fh.write(text.encode("utf-8"))
            except Exception as e:
                logging.warning(f"Could not rewrite export.log: {e}")

        for root, _, files in os.walk(walk_root):
            for fname in files:
                full = os.path.join(root, fname)
                try:
                    with open(full, "rb") as fh:
                        content = fh.read()
                    try:
                        text = content.decode("utf-8")
                    except Exception:
                        # not text, skip
                        continue
                    original = text
                    for src, dst in DATASET_REPLACEMENTS:
                        text = text.replace(src, dst)
                    if text != original:
                        with open(full, "wb") as fh:
                            fh.write(text.encode("utf-8"))
                except Exception as e:
                    logging.warning(f"Could not process {full}: {e}")

        # Repack in PAX format, adding first the root directory and then export.log
        with tarfile.open(archive_path, "w:gz", format=tarfile.PAX_FORMAT) as tar:
            base_path = walk_root
            arc_base = top_level_dir or os.path.basename(walk_root)
            dir_info = tarfile.TarInfo(name=arc_base.rstrip("/") + "/")
            dir_info.type = tarfile.DIRTYPE
            dir_info.mode = 0o755
            dir_info.mtime = int(datetime.now().timestamp())
            tar.addfile(dir_info)

            # 2) export.log if it exists
            export_log_fs = os.path.join(base_path, "export.log")
            if os.path.isfile(export_log_fs):
                tar.add(export_log_fs, arcname=f"{arc_base}/export.log")

            # 3) add all intermediate folders explicitly
            added_dirs = set([arc_base.rstrip("/") + "/"])
            for root, dirs, files in os.walk(base_path):
                for d in dirs:
                    full_dir = os.path.join(root, d)
                    rel_dir = os.path.relpath(full_dir, base_path).replace("\\", "/")
                    arc_dir = f"{arc_base}/{_replace_path_components(rel_dir)}".rstrip("/") + "/"
                    if arc_dir not in added_dirs:
                        d_info = tarfile.TarInfo(name=arc_dir)
                        d_info.type = tarfile.DIRTYPE
                        try:
                            st = os.stat(full_dir)
                            d_info.mode = st.st_mode
                            d_info.mtime = int(st.st_mtime)
                        except Exception:
                            d_info.mode = 0o755
                            d_info.mtime = int(datetime.now().timestamp())
                        tar.addfile(d_info)
                        added_dirs.add(arc_dir)

            # 4) rest of files (excluding export.log)
            for root, dirs, files in os.walk(base_path):
                for fname in files:
                    if fname == "export.log":
                        continue
                    full = os.path.join(root, fname)
                    rel = os.path.relpath(full, base_path)
                    arcname = os.path.join(arc_base, _replace_path_components(rel)).replace("\\", "/")
                    tar.add(full, arcname=arcname)

        # Clean up temporary intermediate directory (not the one used by the entire flow)
        try:
            shutil.rmtree(temp_dir)
        except Exception as e:
            logging.warning(f"Could not remove temporary directory {temp_dir}: {e}")

    def _fix_collection_dependencies(self, collection_dir: str, available_cards: set) -> None:
        """Fix dependencies in collection files"""

        for filename in os.listdir(collection_dir):
            if not filename.endswith(".yaml"):
                continue
                
            collection_path = os.path.join(collection_dir, filename)
            try:
                with open(collection_path, 'r', encoding='utf-8') as f:
                    collection_data = yaml.safe_load(f)
                
                if not collection_data:
                    continue
                
                # If items exist, clean those referencing missing Cards    
                items = collection_data.get('items', [])
                if items:
                    fixed_items = []
                    removed_count = 0
                    
                    limit = Settings.metabase_log_item_limit
                    logged = 0
                    for item in items:
                        if item.get('model') == 'card' and item.get('id') not in available_cards:
                            if logged < limit:
                                logging.warning(f"Removing missing Card item: {item.get('id')} in collection {filename}")
                                logged += 1
                            removed_count += 1
                    if removed_count > logged:
                        logging.warning(f"... and {removed_count - logged} more removed items not shown")
                        continue
                        fixed_items.append(item)
                    
                    if removed_count > 0:
                        collection_data['items'] = fixed_items
                        with open(collection_path, 'w', encoding='utf-8') as f:
                            yaml.safe_dump(collection_data, f, default_flow_style=False, allow_unicode=True)
                        logging.info(f"Collection {filename}: removed {removed_count} items with missing Cards")
            except Exception as e:
                logging.warning(f"Could not process collection {filename}: {e}")




    def _fix_dashboard_dependencies(self, dashboard_dir: str, available_cards: set) -> None:
        """Fix dependencies in dashboard files"""
        
        for filename in os.listdir(dashboard_dir):
            if not filename.endswith(".yaml"):
                continue
                
            dashboard_path = os.path.join(dashboard_dir, filename)
            try:
                with open(dashboard_path, 'r', encoding='utf-8') as f:
                    dashboard_data = yaml.safe_load(f)
                
                if not dashboard_data:
                    continue

                # Clean dashcards with references to missing Cards
                original_dashcards = dashboard_data.get('dashcards', [])
                fixed_dashcards = []
                removed_count = 0
                
                limit = Settings.metabase_log_item_limit
                logged = 0
                for dashcard in original_dashcards:
                    card_id = dashcard.get('card_id')
                    if card_id and card_id not in available_cards:
                        if logged < limit:
                            logging.warning(f"Removing dashcard with missing Card: {card_id} in dashboard {filename}")
                            logged += 1
                        removed_count += 1
                        continue

                    # Also clean source_card_id if it doesn't exist
                    if dashcard.get('source_card_id') and dashcard.get('source_card_id') not in available_cards:
                        if logged < limit:
                            logging.info(f"Setting source_card_id to null for missing Card: {dashcard.get('source_card_id')} in dashboard {filename}")
                            logged += 1
                        dashcard['source_card_id'] = None
                    
                    fixed_dashcards.append(dashcard)
                
                if removed_count > 0:
                    dashboard_data['dashcards'] = fixed_dashcards
                    with open(dashboard_path, 'w', encoding='utf-8') as f:
                        yaml.safe_dump(dashboard_data, f, default_flow_style=False, allow_unicode=True)
                    logging.info(f"Dashboard {filename}: removed {removed_count} dashcards with missing Cards")

            except Exception as e:
                logging.warning(f"Could not process dashboard {filename}: {e}")


    def _validate_and_fix_dependencies(self, extracted_dir: str) -> None:
        """
        Validate and fix missing dependencies in the serialization file.
        Remove references to Cards that do not exist in the export.
        """

        logging.debug(f"DEBUG: _validate_and_fix_dependencies starting in: {extracted_dir}")

        try:
            # First, gather all available Cards in the export
            available_cards = set()
            card_dir = os.path.join(extracted_dir, "cards")

            logging.debug("DEBUG: Exploring entire structure to find Cards...")
            for root, dirs, files in os.walk(extracted_dir):
                for file in files:
                    if file.endswith(".yaml"):
                        file_path = os.path.join(root, file)
                        try:
                            with open(file_path, 'r', encoding='utf-8') as f:
                                content = yaml.safe_load(f)

                            # If the YAML file appears to be a Card (has dataset_query or display)
                            if content and ('dataset_query' in content or 'display' in content):
                                # Extract ID from content or filename
                                card_id = content.get('id') or file.replace('.yaml', '')
                                available_cards.add(card_id)
                        except Exception as e:
                            continue
            
            if os.path.exists(card_dir):
                card_files = os.listdir(card_dir)
                logging.debug(f"DEBUG: Files in cards/: {card_files}")

                for filename in card_files:
                    if filename.endswith(".yaml"):
                        card_id = filename.replace(".yaml", "")
                        available_cards.add(card_id)
                        logging.debug(f"DEBUG: Card available: {card_id}")

            # Constantly check for a specific Card for debugging (is a card recurrently missing)
            #TODOO: REMOVE CARD OF METABASE DEV
            logging.debug(f"DEBUG: Cards available in export: {len(available_cards)}")
            if "gtG6lBdjJi_HmPm1uL1xG" in available_cards:
                logging.debug("DEBUG: *** gtG6lBdjJi_HmPm1uL1xG IS available ***")
            else:
                logging.debug("DEBUG: *** gtG6lBdjJi_HmPm1uL1xG IS NOT available ***")

            # Review dashboards and clean up references to missing Cards
            dashboard_dir = os.path.join(extracted_dir, "dashboards")
            if os.path.exists(dashboard_dir):
                self._fix_dashboard_dependencies(dashboard_dir, available_cards)

            # Review collections as well
            collection_dir = os.path.join(extracted_dir, "collections")
            if os.path.exists(collection_dir):
                self._fix_collection_dependencies(collection_dir, available_cards)
            
            
            self._fix_card_internal_dependencies(extracted_dir, available_cards)
            
            # Eliminar archivos YAML de Cards no utilizadas
            self._remove_unused_card_files(extracted_dir, available_cards)
                
        except Exception as e:
            logging.error(f"Error validando dependencias: {e}")
            raise
        

    def _remove_unused_card_files(self, extracted_dir: str, referenced_cards: set) -> None:
        """
        Delete YAML files of Cards that are not referenced in any dashboard or collection,
        and set source_card_id to null to prepare for production
        """
        card_dir = os.path.join(extracted_dir, "cards")
        if not os.path.exists(card_dir):
            return
        
        # Get all Cards that are actually used in dashboards or collections
        dashboard_dir = os.path.join(extracted_dir, "dashboards")
        collection_dir = os.path.join(extracted_dir, "collections")
        
        used_cards = set()
        
        # Found Cards referenced in dashboards
        if os.path.exists(dashboard_dir):
            for filename in os.listdir(dashboard_dir):
                if not filename.endswith(".yaml"):
                    continue
                
                dashboard_path = os.path.join(dashboard_dir, filename)
                try:
                    with open(dashboard_path, 'r', encoding='utf-8') as f:
                        dashboard_data = yaml.safe_load(f)
                    
                    if dashboard_data and 'dashcards' in dashboard_data:
                        for dashcard in dashboard_data['dashcards']:
                            card_id = dashcard.get('card_id')
                            if card_id and card_id in referenced_cards:
                                used_cards.add(card_id)
                            
                            # Also consider source_card_id references
                            source_card_id = dashcard.get('source_card_id')
                            if source_card_id and source_card_id in referenced_cards:
                                used_cards.add(source_card_id)
                                
                except Exception as e:
                    logging.warning(f"Could not analyze dashboard {filename} for used Cards: {e}")

        # Found Cards referenced in collections
        if os.path.exists(collection_dir):
            for filename in os.listdir(collection_dir):
                if not filename.endswith(".yaml"):
                    continue
                
                collection_path = os.path.join(collection_dir, filename)
                try:
                    with open(collection_path, 'r', encoding='utf-8') as f:
                        collection_data = yaml.safe_load(f)
                    
                    if collection_data and 'items' in collection_data:
                        for item in collection_data['items']:
                            if item.get('model') == 'card' and item.get('id') in referenced_cards:
                                used_cards.add(item.get('id'))
                                
                except Exception as e:
                    logging.warning(f"Could not analyze collection {filename} for used Cards: {e}")

        # Delete YAML files of unused Cards
        removed_count = 0
        for filename in os.listdir(card_dir):
            if not filename.endswith(".yaml"):
                continue
            
            card_id = filename.replace(".yaml", "")
            if card_id not in used_cards:
                card_path = os.path.join(card_dir, filename)
                try:
                    os.remove(card_path)
                    removed_count += 1
                
                except Exception as e:
                    logging.warning(f"Could not delete unused Card {filename}: {e}")

        if removed_count > 0:
            logging.info(f"Deleted {removed_count} YAML files of unused Cards for production")


    def _fix_card_internal_dependencies(self, extracted_dir: str, available_cards: set) -> None:
        """
        Clean internal dependencies in Cards that reference missing Cards.
        for references to other Cards within Card definitions.
        
        This is critical because Cards may have internal references to other Cards
        that are not included in the export, causing errors during import.
        """
        
        logging.debug(f"DEBUG: Cleaning internal dependencies of Cards in: {extracted_dir}")
        no_problem_log_count = 0
        
        # Search for all YAML files that are Cards in the entire structure
        card_files = []
        for root, dirs, files in os.walk(extracted_dir):
            for file in files:
                if file.endswith(MetabaseConstants.YAML_EXT):
                    file_path = os.path.join(root, file)
                    try:
                        with open(file_path, 'r', encoding='utf-8') as f:
                            content = yaml.safe_load(f)
                        
                        # If the YAML file looks like a Card (has dataset_query or display)
                        if content and ('dataset_query' in content or 'display' in content):
                            card_files.append(file_path)
                    except Exception as e:
                        continue

        logging.debug(f"DEBUG: Found {len(card_files)} Card files to clean")

        for card_path in card_files:
            filename = os.path.basename(card_path)
            card_id = filename.replace(".yaml", "")
            
            try:
                with open(card_path, 'r', encoding='utf-8') as f:
                    card_data = yaml.safe_load(f)
                
                if not card_data:
                    continue
                
                # Search and clean references to missing Cards in different fields
                modified = False
                
                # 0. AGGRESSIVE SEARCH: If the Card contains references to gtG6lBdjJi_HmPm1uL1xG
                card_content_str = str(card_data)
                if "gtG6lBdjJi_HmPm1uL1xG" in card_content_str:
                    logging.debug(f"DEBUG: *** Card {card_id} CONTAINS REFERENCE TO gtG6lBdjJi_HmPm1uL1xG ***")
                    logging.debug(f"DEBUG: Contexto donde aparece: {card_content_str[card_content_str.find('gtG6lBdjJi_HmPm1uL1xG')-50:card_content_str.find('gtG6lBdjJi_HmPm1uL1xG')+100]}")
                    
                    # Recursive cleaning of all references to gtG6lBdjJi_HmPm1uL1xG
                    def clean_references_recursive(obj):
                        if isinstance(obj, dict):
                            cleaned = {}
                            for key, value in obj.items():
                                if value == "gtG6lBdjJi_HmPm1uL1xG":
                                    logging.warning(f"Card {card_id}: Removing direct reference gtG6lBdjJi_HmPm1uL1xG in field '{key}'")
                                    cleaned[key] = None
                                elif isinstance(value, str) and "gtG6lBdjJi_HmPm1uL1xG" in value:
                                    logging.warning(f"Card {card_id}: Removing reference in string '{key}': {value}")
                                    cleaned[key] = value.replace("gtG6lBdjJi_HmPm1uL1xG", "")
                                else:
                                    cleaned[key] = clean_references_recursive(value)
                            return cleaned
                        elif isinstance(obj, list):
                            cleaned = []
                            for item in obj:
                                if item == "gtG6lBdjJi_HmPm1uL1xG":
                                    logging.warning(f"Card {card_id}: Removing item gtG6lBdjJi_HmPm1uL1xG from list")
                                    continue  # Skip this item
                                elif isinstance(item, str) and "gtG6lBdjJi_HmPm1uL1xG" in item:
                                    logging.warning(f"Card {card_id}: Cleaning string in list: {item}")
                                    cleaned.append(item.replace("gtG6lBdjJi_HmPm1uL1xG", ""))
                                else:
                                    cleaned.append(clean_references_recursive(item))
                            return cleaned
                        else:
                            return obj
                    
                    cleaned_card_data = clean_references_recursive(card_data)
                    if cleaned_card_data != card_data:
                        card_data = cleaned_card_data
                        modified = True
                        logging.debug(f"DEBUG: Card {card_id}: Referencias a gtG6lBdjJi_HmPm1uL1xG limpiadas recursivamente")
                
                # 1. Clean source_table if it references a missing Card
                if 'dataset_query' in card_data:
                    dataset_query = card_data['dataset_query']
                    
                    # Clean source-table that may reference Cards
                    if 'query' in dataset_query and 'source-table' in dataset_query['query']:
                        source_table = dataset_query['query']['source-table']
                        # Only clean card__ references
                        if isinstance(source_table, str) and source_table.startswith('card__'):
                            referenced_card_id = source_table.replace('card__', '')
                            if referenced_card_id not in available_cards:
                                logging.warning(f"Card {card_id}: Removing source-table reference to missing Card: {referenced_card_id}")
                                dataset_query['query']['source-table'] = None
                                modified = True
                
                # 2. Clean joins that reference missing Cards
                if 'dataset_query' in card_data and 'query' in card_data['dataset_query']:
                    query = card_data['dataset_query']['query']
                    if 'joins' in query and isinstance(query['joins'], list):
                        cleaned_joins = []
                        for join in query['joins']:
                            if 'source-table' in join:
                                join_source = join['source-table']
                                if isinstance(join_source, str):
                                    if join_source.startswith('card__'):
                                        referenced_card_id = join_source.replace('card__', '')
                                        if referenced_card_id not in available_cards:
                                            logging.warning(f"Card {card_id}: Removing join with missing Card: {referenced_card_id}")
                                            modified = True
                                            continue  # Skip this join
                                    elif len(join_source) > 10 and join_source not in available_cards:
                                        logging.warning(f"Card {card_id}: Removing join with direct reference to missing Card: {join_source}")
                                        modified = True
                                        continue  # Skip this join
                            cleaned_joins.append(join)
                        
                        if len(cleaned_joins) != len(query['joins']):
                            query['joins'] = cleaned_joins
                            modified = True
                
                # 3. Clean references in aggregation and filter fields
                if 'dataset_query' in card_data and 'query' in card_data['dataset_query']:
                    query = card_data['dataset_query']['query']
                

                
                # If modifications were made, save the file
                if modified:
                    with open(card_path, 'w', encoding='utf-8') as f:
                        yaml.safe_dump(card_data, f, default_flow_style=False, allow_unicode=True)
                else:
                    limit = Settings.metabase_log_item_limit
                    if no_problem_log_count < limit:
                        logging.debug(f"DEBUG: Card {card_id}: No problematic dependencies found")
                        no_problem_log_count += 1
                    elif no_problem_log_count == limit:
                        logging.debug(f"DEBUG: ... and more Cards with no problematic dependencies (limited to {limit} logs)")
                        no_problem_log_count += 1
            except Exception as e:
                logging.error(f"Error: Error processing Card {filename}: {e}")

    def _remove_problematic_cards(self, archive_path: str, problematic_cards: list) -> str:
        """
        Remove specific problematic cards from the serialization archive.
        
        Args:
            archive_path: Path to the original archive
            problematic_cards: List of card IDs to remove
            
        Returns:
            Path to the cleaned archive
        """
        if not problematic_cards:
            return archive_path
            
        logging.info(f"Removing {len(problematic_cards)} problematic cards: {', '.join(problematic_cards)}")
        
        temp_dir = tempfile.mkdtemp()
        cleaned_archive_path = archive_path.replace('.tar.gz', '_cleaned.tar.gz')
        
        try:
            # Extract original archive
            with tarfile.open(archive_path, "r:gz") as tar:
                tar.extractall(path=temp_dir)
            
            # Find content directory
            extracted_content = None
            for item in os.listdir(temp_dir):
                item_path = os.path.join(temp_dir, item)
                if os.path.isdir(item_path) and 'cards' in os.listdir(item_path):
                    extracted_content = item_path
                    break
            
            if not extracted_content:
                logging.error("Could not find cards directory in extracted archive")
                return archive_path
            
            cards_dir = os.path.join(extracted_content, 'cards')
            if os.path.exists(cards_dir):
                # Remove problematic card files
                removed_count = 0
                for card_id in problematic_cards:
                    card_files = [f for f in os.listdir(cards_dir) if f.startswith(f"{card_id}_")]
                    for card_file in card_files:
                        card_path = os.path.join(cards_dir, card_file)
                        os.remove(card_path)
                        logging.info(f"Removed problematic card file: {card_file}")
                        removed_count += 1
                
                logging.info(f"Removed {removed_count} files for {len(problematic_cards)} problematic cards")
                
                # Clean dashboard references to removed cards
                self._clean_dashboard_references_to_cards(extracted_content, problematic_cards)
                
                # Create new archive
                with tarfile.open(cleaned_archive_path, "w:gz") as tar:
                    tar.add(extracted_content, arcname=os.path.basename(extracted_content))
                
                logging.info(f"Created cleaned archive: {cleaned_archive_path}")
                return cleaned_archive_path
            else:
                logging.warning("Cards directory not found in archive")
                return archive_path
                
        except Exception as e:
            logging.error(f"Error removing problematic cards: {e}")
            return archive_path
        finally:
            # Clean up temp directory
            try:
                shutil.rmtree(temp_dir)
            except Exception as e:
                logging.warning(f"Could not clean up temp directory: {e}")

    def _clean_dashboard_references_to_cards(self, extracted_content: str, removed_cards: list) -> None:
        """Remove references to removed cards from dashboard files"""
        dashboards_dir = os.path.join(extracted_content, 'dashboards')
        if not os.path.exists(dashboards_dir):
            return
            
        removed_cards_set = set(removed_cards)
        
        for filename in os.listdir(dashboards_dir):
            if not filename.endswith(".yaml"):
                continue
                
            dashboard_path = os.path.join(dashboards_dir, filename)
            try:
                with open(dashboard_path, 'r', encoding='utf-8') as f:
                    dashboard_data = yaml.safe_load(f)
                
                if not dashboard_data:
                    continue
                
                # Clean dashcards referencing removed cards
                original_dashcards = dashboard_data.get('dashcards', [])
                fixed_dashcards = []
                removed_count = 0
                
                for dashcard in original_dashcards:
                    card_id = dashcard.get('card_id')
                    if card_id and str(card_id) in removed_cards_set:
                        removed_count += 1
                        logging.info(f"Removing dashcard reference to removed card {card_id} from dashboard {filename}")
                    else:
                        fixed_dashcards.append(dashcard)
                
                if removed_count > 0:
                    dashboard_data['dashcards'] = fixed_dashcards
                    with open(dashboard_path, 'w', encoding='utf-8') as f:
                        yaml.safe_dump(dashboard_data, f, default_flow_style=False, allow_unicode=True)
                    logging.info(f"Dashboard {filename}: removed {removed_count} references to problematic cards")
                    
            except Exception as e:
                logging.warning(f"Could not process dashboard {filename}: {e}")