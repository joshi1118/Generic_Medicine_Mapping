import os
import sys
import json
import threading
import time
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from rapidfuzz import process, fuzz
import customtkinter as ctk
from customtkinter import filedialog
from tkinter import ttk, messagebox
import pyperclip


@dataclass
class Medicine:
    generic_name: str
    medicine_name: str
    price: str
    pack_size: str


class MedicineDatabase:
    def __init__(self, file_path: str):
        self.file_path = file_path
        self.medicines: List[Medicine] = []
        self.generic_names: List[str] = []
        self.substitute_names: List[str] = []
        self.df: Optional[pd.DataFrame] = None
        # Search indexes
        self.generic_to_medicines: Dict[str, List[Medicine]] = {}
        self.substitute_to_generic: Dict[str, str] = {}
        self.substitute_to_medicine: Dict[str, Medicine] = {}
        self.load_data()

    def load_data(self) -> None:
        self.df = pd.read_excel(self.file_path)
        self._parse_columns()
        self._load_medicines()
        self._build_indexes()

    def _parse_columns(self) -> None:
        col_map = {}
        for col in self.df.columns:
            col_lower = col.lower().strip()
            if any(keyword in col_lower for keyword in ['generic', 'generic name', 'generic medicine']):
                col_map['generic'] = col
            elif col_lower == 'field1' or any(keyword in col_lower for keyword in ['medicine', 'substitute', 'name', 'product']):
                col_map['medicine'] = col
            elif col_lower == 'field2' or any(keyword in col_lower for keyword in ['price', 'cost', 'rate']):
                col_map['price'] = col
            elif col_lower == 'field3' or any(keyword in col_lower for keyword in ['pack', 'size', 'quantity']):
                col_map['pack'] = col
        if len(col_map) < 4:
            col_map = {
                'generic': self.df.columns[1],
                'medicine': self.df.columns[2],
                'price': self.df.columns[3],
                'pack': self.df.columns[4]
            }
        self.col_map = col_map

    def _load_medicines(self) -> None:
        self.medicines = []
        current_generic = ""
        for idx, row in self.df.iterrows():
            generic_val = row[self.col_map['generic']]
            if pd.notna(generic_val) and str(generic_val).strip() and str(generic_val).strip().lower() != 'nan' and str(generic_val).strip().lower() != 's.no.':
                current_generic = str(generic_val).strip()
            if current_generic:
                medicine_name = str(row[self.col_map['medicine']]).strip() if pd.notna(row[self.col_map['medicine']]) else ""
                price = str(row[self.col_map['price']]).strip() if pd.notna(row[self.col_map['price']]) else ""
                pack_size = str(row[self.col_map['pack']]).strip() if pd.notna(row[self.col_map['pack']]) else ""
                if medicine_name and medicine_name.lower() != 'nan':
                    medicine = Medicine(
                        generic_name=current_generic,
                        medicine_name=medicine_name,
                        price=price,
                        pack_size=pack_size
                    )
                    self.medicines.append(medicine)
        self.generic_names = sorted(list(set(m.generic_name for m in self.medicines)))
        self.substitute_names = [m.medicine_name for m in self.medicines]

    def _build_indexes(self) -> None:
        # Build generic -> medicines index
        self.generic_to_medicines = {}
        for med in self.medicines:
            if med.generic_name not in self.generic_to_medicines:
                self.generic_to_medicines[med.generic_name] = []
            self.generic_to_medicines[med.generic_name].append(med)
        
        # Build substitute -> generic and substitute -> medicine indexes
        self.substitute_to_generic = {}
        self.substitute_to_medicine = {}
        for med in self.medicines:
            self.substitute_to_generic[med.medicine_name.lower()] = med.generic_name
            self.substitute_to_medicine[med.medicine_name.lower()] = med

    def get_all_generics(self) -> List[str]:
        return self.generic_names
    
    def get_all_substitutes(self) -> List[str]:
        return self.substitute_names

    def get_substitutes_by_generic(self, generic_name: str) -> List[Medicine]:
        return self.generic_to_medicines.get(generic_name, [])
    
    def get_generic_by_substitute(self, substitute_name: str) -> Optional[str]:
        return self.substitute_to_generic.get(substitute_name.lower(), None)
    
    def get_medicine_by_substitute(self, substitute_name: str) -> Optional[Medicine]:
        return self.substitute_to_medicine.get(substitute_name.lower(), None)

    def get_total_medicines(self) -> int:
        return len(self.medicines)

    def get_total_generics(self) -> int:
        return len(self.generic_names)


@dataclass
class SearchResult:
    medicines: List[Medicine]
    matched_generic: Optional[str] = None
    matched_substitute: Optional[Medicine] = None
    search_method: Optional[str] = None  # "generic", "substitute"

class SearchEngine:
    def __init__(self, database: MedicineDatabase):
        self.database = database

    def search(self, query: str, limit: int = 10) -> SearchResult:
        query = query.strip()
        query_lower = query.lower().replace(' ', '')
        if not query:
            return SearchResult(medicines=[], matched_generic=None, matched_substitute=None, search_method=None)
        
        # Priority 1: Exact Generic Match
        for generic in self.database.get_all_generics():
            if generic.lower() == query.lower():
                return SearchResult(
                    medicines=self.database.get_substitutes_by_generic(generic),
                    matched_generic=generic,
                    matched_substitute=None,
                    search_method="generic"
                )
        
        # Priority 2: Partial Generic Match
        for generic in self.database.get_all_generics():
            if query_lower in generic.lower().replace(' ', ''):
                return SearchResult(
                    medicines=self.database.get_substitutes_by_generic(generic),
                    matched_generic=generic,
                    matched_substitute=None,
                    search_method="generic"
                )
        
        # Priority 3: Exact Substitute Match
        exact_sub = self.database.get_medicine_by_substitute(query)
        if exact_sub:
            return SearchResult(
                medicines=self.database.get_substitutes_by_generic(exact_sub.generic_name),
                matched_generic=exact_sub.generic_name,
                matched_substitute=exact_sub,
                search_method="substitute"
            )
        
        # Priority 4: Partial Substitute Match
        for sub in self.database.get_all_substitutes():
            if query_lower in sub.lower().replace(' ', ''):
                med = self.database.get_medicine_by_substitute(sub)
                if med:
                    return SearchResult(
                        medicines=self.database.get_substitutes_by_generic(med.generic_name),
                        matched_generic=med.generic_name,
                        matched_substitute=med,
                        search_method="substitute"
                    )
        
        # Priority 5: Fuzzy Match (both generics and substitutes)
        all_terms = self.database.get_all_generics() + self.database.get_all_substitutes()
        matches = process.extract(
            query,
            all_terms,
            scorer=fuzz.WRatio,
            limit=limit
        )
        
        if not matches:
            return SearchResult(medicines=[], matched_generic=None, matched_substitute=None, search_method=None)
        
        best_match = matches[0]
        best_term = best_match[0]
        best_score = best_match[1]
        
        if best_score < 60:
            return SearchResult(medicines=[], matched_generic=None, matched_substitute=None, search_method=None)
        
        # Check if best term is a generic
        if best_term in self.database.get_all_generics():
            return SearchResult(
                medicines=self.database.get_substitutes_by_generic(best_term),
                matched_generic=best_term,
                matched_substitute=None,
                search_method="generic"
            )
        else:
            # Must be a substitute
            med = self.database.get_medicine_by_substitute(best_term)
            if med:
                return SearchResult(
                    medicines=self.database.get_substitutes_by_generic(med.generic_name),
                    matched_generic=med.generic_name,
                    matched_substitute=med,
                    search_method="substitute"
                )
        
        return SearchResult(medicines=[], matched_generic=None, matched_substitute=None, search_method=None)


class AutocompleteEngine:
    def __init__(self, database: MedicineDatabase):
        self.database = database

    def get_suggestions(self, query: str, limit: int = 15) -> List[str]:
        query = query.strip().lower().replace(' ', '')
        if not query:
            return []
        
        suggestions = []
        
        # First add matching generics
        for generic in self.database.get_all_generics():
            if query in generic.lower().replace(' ', ''):
                suggestions.append(generic)
        
        # Then add matching substitutes
        for sub in self.database.get_all_substitutes():
            if query in sub.lower().replace(' ', ''):
                suggestions.append(sub)
        
        # Remove duplicates while preserving order
        seen = set()
        unique_suggestions = []
        for s in suggestions:
            if s not in seen:
                seen.add(s)
                unique_suggestions.append(s)
        
        # Sort by length (shorter first) and limit
        unique_suggestions = sorted(unique_suggestions, key=lambda x: len(x))
        return unique_suggestions[:limit]


class SettingsManager:
    def __init__(self, settings_file: str = 'settings.json'):
        self.settings_file = settings_file
        self.settings = self.load_settings()

    def load_settings(self) -> Dict:
        default_settings = {
            'dark_mode': False,
            'search_history': []
        }
        if os.path.exists(self.settings_file):
            try:
                with open(self.settings_file, 'r') as f:
                    return {**default_settings, **json.load(f)}
            except:
                return default_settings
        return default_settings

    def save_settings(self) -> None:
        with open(self.settings_file, 'w') as f:
            json.dump(self.settings, f, indent=4)

    def get_dark_mode(self) -> bool:
        return self.settings.get('dark_mode', False)

    def set_dark_mode(self, value: bool) -> None:
        self.settings['dark_mode'] = value
        self.save_settings()

    def get_search_history(self) -> List[str]:
        return self.settings.get('search_history', [])

    def add_to_history(self, query: str) -> None:
        history = self.get_search_history()
        if query in history:
            history.remove(query)
        history.insert(0, query)
        self.settings['search_history'] = history[:20]
        self.save_settings()

    def clear_history(self) -> None:
        self.settings['search_history'] = []
        self.save_settings()


class MedicineApp:
    def __init__(self):
        self.settings = SettingsManager()
        self.database = None
        self.search_engine = None
        self.autocomplete_engine = None
        self.current_results = []
        self.loading_complete = False
        
        self.setup_window()
        self.setup_ui()
        self.load_data_async()
        self.bind_shortcuts()

    def setup_window(self) -> None:
        ctk.set_appearance_mode("dark" if self.settings.get_dark_mode() else "light")
        ctk.set_default_color_theme("blue")
        
        self.root = ctk.CTk()
        self.root.title("Medicine Substitute Finder")
        self.root.geometry("1200x800")
        self.root.minsize(1000, 600)
        
        self.root.grid_rowconfigure(1, weight=1)
        self.root.grid_columnconfigure(0, weight=1)

    def setup_ui(self) -> None:
        self.create_header()
        self.create_main_content()
        self.create_footer()
        self.create_loading_screen()

    def create_loading_screen(self) -> None:
        self.loading_frame = ctk.CTkFrame(self.root)
        self.loading_frame.grid(row=0, column=0, rowspan=3, sticky="nsew")
        self.loading_frame.grid_rowconfigure(0, weight=1)
        self.loading_frame.grid_columnconfigure(0, weight=1)
        
        loading_label = ctk.CTkLabel(
            self.loading_frame,
            text="Loading Medicine Database...",
            font=("Arial", 24, "bold")
        )
        loading_label.grid(row=0, column=0, pady=20)
        
        self.progress_bar = ctk.CTkProgressBar(self.loading_frame, width=400)
        self.progress_bar.grid(row=1, column=0, pady=20)
        self.progress_bar.start()

    def create_header(self) -> None:
        self.header_frame = ctk.CTkFrame(self.root, height=100)
        self.header_frame.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
        self.header_frame.grid_columnconfigure(0, weight=1)
        
        title_label = ctk.CTkLabel(
            self.header_frame,
            text="💊 Medicine Substitute Finder",
            font=("Arial", 28, "bold")
        )
        title_label.grid(row=0, column=0, pady=(15, 5))
        
        subtitle_label = ctk.CTkLabel(
            self.header_frame,
            text="Find affordable medicine alternatives instantly",
            font=("Arial", 12)
        )
        subtitle_label.grid(row=1, column=0, pady=(0, 10))

    def create_main_content(self) -> None:
        self.main_frame = ctk.CTkFrame(self.root)
        self.main_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=5)
        self.main_frame.grid_rowconfigure(0, weight=1)
        self.main_frame.grid_columnconfigure(0, weight=1)
        
        self.left_panel = ctk.CTkFrame(self.main_frame, width=850)
        self.left_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        self.left_panel.grid_rowconfigure(2, weight=1)
        self.left_panel.grid_columnconfigure(0, weight=1)
        
        self.create_search_area()
        self.create_results_area()
        
        self.right_panel = ctk.CTkFrame(self.main_frame, width=250)
        self.right_panel.grid(row=0, column=1, sticky="ns", padx=(5, 0))
        self.right_panel.grid_rowconfigure(1, weight=1)
        
        self.create_sidebar()

    def create_search_area(self) -> None:
        search_container = ctk.CTkFrame(self.left_panel)
        search_container.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
        search_container.grid_columnconfigure(0, weight=1)
        
        search_label = ctk.CTkLabel(
            search_container,
            text="Search Medicine / Generic Name:",
            font=("Arial", 12, "bold")
        )
        search_label.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 5))
        
        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", self.on_search_change)
        
        self.search_entry = ctk.CTkEntry(
            search_container,
            textvariable=self.search_var,
            placeholder_text="Enter medicine name...",
            font=("Arial", 14),
            height=40
        )
        self.search_entry.grid(row=1, column=0, sticky="ew", padx=(0, 5))
        
        self.autocomplete_listbox = ctk.CTkScrollableFrame(
            search_container,
            height=150
        )
        self.autocomplete_listbox.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(5, 0))
        self.autocomplete_listbox.grid_remove()
        
        button_frame = ctk.CTkFrame(search_container)
        button_frame.grid(row=1, column=1, padx=5)
        
        search_btn = ctk.CTkButton(
            button_frame,
            text="🔍 Search",
            command=self.perform_search,
            width=100,
            height=40
        )
        search_btn.grid(row=0, column=0, padx=2)
        
        clear_btn = ctk.CTkButton(
            button_frame,
            text="🗑️ Clear",
            command=self.clear_search,
            width=100,
            height=40,
            fg_color="gray"
        )
        clear_btn.grid(row=0, column=1, padx=2)
        
        export_btn = ctk.CTkButton(
            button_frame,
            text="📤 Export",
            command=self.export_results,
            width=100,
            height=40,
            fg_color="green"
        )
        export_btn.grid(row=0, column=2, padx=2)

    def create_results_area(self) -> None:
        results_container = ctk.CTkFrame(self.left_panel)
        results_container.grid(row=2, column=0, sticky="nsew", padx=10, pady=10)
        results_container.grid_rowconfigure(2, weight=1)
        results_container.grid_columnconfigure(0, weight=1)
        
        # Result header frame
        self.result_header_frame = ctk.CTkFrame(results_container)
        self.result_header_frame.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.result_header_frame.grid_remove()
        
        self.result_header_label = ctk.CTkLabel(
            self.result_header_frame,
            text="",
            font=("Arial", 11),
            wraplength=800,
            justify="left"
        )
        self.result_header_label.grid(row=0, column=0, sticky="w", padx=10, pady=10)
        
        results_label = ctk.CTkLabel(
            results_container,
            text="Search Results:",
            font=("Arial", 12, "bold")
        )
        results_label.grid(row=1, column=0, sticky="w", pady=(0, 5))
        
        columns = ("medicine", "price", "pack")
        self.tree = ttk.Treeview(
            results_container,
            columns=columns,
            show="headings",
            selectmode="browse"
        )
        
        self.tree.heading("medicine", text="Medicine Name", command=lambda: self.sort_column("medicine", False))
        self.tree.heading("price", text="Price", command=lambda: self.sort_column("price", False))
        self.tree.heading("pack", text="Pack Size", command=lambda: self.sort_column("pack", False))
        
        self.tree.column("medicine", width=400)
        self.tree.column("price", width=150)
        self.tree.column("pack", width=150)
        
        scrollbar_y = ttk.Scrollbar(results_container, orient="vertical", command=self.tree.yview)
        scrollbar_x = ttk.Scrollbar(results_container, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scrollbar_y.set, xscrollcommand=scrollbar_x.set)
        
        self.tree.grid(row=2, column=0, sticky="nsew")
        scrollbar_y.grid(row=2, column=1, sticky="ns")
        scrollbar_x.grid(row=3, column=0, sticky="ew")
        
        self.tree.bind("<Double-1>", self.on_double_click)
        
        self.style = ttk.Style()
        self.update_tree_style()

    def update_tree_style(self) -> None:
        is_dark = self.settings.get_dark_mode()
        bg_color = "#2b2b2b" if is_dark else "#ffffff"
        fg_color = "#ffffff" if is_dark else "#000000"
        alt_bg = "#3a3a3a" if is_dark else "#f0f0f0"
        
        self.style.configure("Treeview", background=bg_color, foreground=fg_color, fieldbackground=bg_color)
        self.style.configure("Treeview.Heading", font=("Arial", 10, "bold"))
        self.style.map("Treeview", background=[("selected", "#1f538d")])

    def create_sidebar(self) -> None:
        sidebar_title = ctk.CTkLabel(
            self.right_panel,
            text="📋 Search History",
            font=("Arial", 14, "bold")
        )
        sidebar_title.grid(row=0, column=0, pady=(15, 10), padx=10)
        
        self.history_frame = ctk.CTkScrollableFrame(self.right_panel)
        self.history_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        
        dark_mode_frame = ctk.CTkFrame(self.right_panel)
        dark_mode_frame.grid(row=2, column=0, sticky="ew", padx=10, pady=10)
        
        dark_mode_label = ctk.CTkLabel(dark_mode_frame, text="Dark Mode:")
        dark_mode_label.grid(row=0, column=0, padx=5, pady=10)
        
        self.dark_mode_var = ctk.BooleanVar(value=self.settings.get_dark_mode())
        dark_mode_switch = ctk.CTkSwitch(
            dark_mode_frame,
            variable=self.dark_mode_var,
            command=self.toggle_dark_mode
        )
        dark_mode_switch.grid(row=0, column=1, padx=5, pady=10)
        
        self.update_history()

    def create_footer(self) -> None:
        self.footer_frame = ctk.CTkFrame(self.root, height=60)
        self.footer_frame.grid(row=2, column=0, sticky="ew", padx=10, pady=10)
        
        self.status_label = ctk.CTkLabel(
            self.footer_frame,
            text="Ready",
            font=("Arial", 10)
        )
        self.status_label.grid(row=0, column=0, sticky="w", padx=10, pady=10)
        
        self.counts_label = ctk.CTkLabel(
            self.footer_frame,
            text="Loading...",
            font=("Arial", 10)
        )
        self.counts_label.grid(row=0, column=1, sticky="e", padx=10, pady=10)
        
        self.footer_frame.grid_columnconfigure(0, weight=1)

    def bind_shortcuts(self) -> None:
        self.root.bind("<Control-f>", lambda e: self.search_entry.focus())
        self.root.bind("<Control-e>", lambda e: self.export_results())
        self.root.bind("<Control-d>", lambda e: self.toggle_dark_mode())
        self.root.bind("<Return>", lambda e: self.perform_search())
        self.root.bind("<Escape>", lambda e: self.clear_search())

    def load_data_async(self) -> None:
        def load():
            try:
                excel_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "500gen_med_subs.xlsx")
                self.database = MedicineDatabase(excel_path)
                self.search_engine = SearchEngine(self.database)
                self.autocomplete_engine = AutocompleteEngine(self.database)
                self.loading_complete = True
                self.root.after(0, self.on_data_loaded)
            except Exception as e:
                self.root.after(0, lambda: self.show_error(f"Failed to load data: {str(e)}"))
        
        thread = threading.Thread(target=load, daemon=True)
        thread.start()

    def on_data_loaded(self) -> None:
        self.loading_frame.grid_forget()
        total_meds = self.database.get_total_medicines()
        total_generics = self.database.get_total_generics()
        self.update_counts(f"Total Medicines: {total_meds} | Total Generics: {total_generics}")
        self.update_status("Database loaded successfully!")

    def on_search_change(self, *args) -> None:
        if not self.loading_complete:
            return
        
        query = self.search_var.get()
        
        if query:
            suggestions = self.autocomplete_engine.get_suggestions(query)
            self.show_autocomplete(suggestions)
        else:
            self.hide_autocomplete()

    def show_autocomplete(self, suggestions: List[str]) -> None:
        for widget in self.autocomplete_listbox.winfo_children():
            widget.destroy()
        
        if not suggestions:
            self.hide_autocomplete()
            return
        
        for i, suggestion in enumerate(suggestions):
            btn = ctk.CTkButton(
                self.autocomplete_listbox,
                text=suggestion,
                command=lambda s=suggestion: self.select_suggestion(s),
                anchor="w",
                fg_color="transparent",
                hover_color=("gray70", "gray30")
            )
            btn.grid(row=i, column=0, sticky="ew", padx=5, pady=2)
        
        self.autocomplete_listbox.grid()

    def hide_autocomplete(self) -> None:
        self.autocomplete_listbox.grid_remove()

    def select_suggestion(self, suggestion: str) -> None:
        self.search_var.set(suggestion)
        self.hide_autocomplete()
        self.perform_search()

    def perform_search(self) -> None:
        if not self.loading_complete:
            return
        
        query = self.search_var.get().strip()
        if not query:
            self.show_error("Please enter a medicine name to search.")
            return
        
        self.hide_autocomplete()
        search_result = self.search_engine.search(query)
        self.current_results = search_result.medicines
        
        self.display_results(search_result)
        
        if search_result.medicines:
            self.settings.add_to_history(query)
            self.update_history()
        
        self.update_counts()

    def display_results(self, search_result: SearchResult) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)
        
        if search_result.medicines:
            # Update result header
            header_text = ""
            if search_result.search_method == "generic":
                header_text = f"Found by Generic Name\nGeneric Medicine: {search_result.matched_generic}\nAvailable Substitutes: {len(search_result.medicines)}"
            elif search_result.search_method == "substitute":
                header_text = f"Found by Substitute Name\nMatched Medicine: {search_result.matched_substitute.medicine_name}\nGeneric Medicine: {search_result.matched_generic}\nAvailable Substitutes: {len(search_result.medicines)}"
            
            self.result_header_label.configure(text=header_text)
            self.result_header_frame.grid()
        else:
            self.result_header_frame.grid_remove()
        
        for i, med in enumerate(search_result.medicines):
            tag = "even" if i % 2 == 0 else "odd"
            self.tree.insert("", "end", values=(med.medicine_name, med.price, med.pack_size), tags=(tag,))
        
        is_dark = self.settings.get_dark_mode()
        self.tree.tag_configure("even", background="#2b2b2b" if is_dark else "#ffffff")
        self.tree.tag_configure("odd", background="#3a3a3a" if is_dark else "#f0f0f0")
        
        if search_result.medicines:
            self.update_status(f"Found {len(search_result.medicines)} substitute(s)")
        else:
            self.update_status("No medicines found")

    def clear_search(self) -> None:
        self.search_var.set("")
        self.hide_autocomplete()
        self.current_results = []
        self.result_header_frame.grid_remove()
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.update_status("Search cleared")
        self.update_counts()

    def on_double_click(self, event) -> None:
        selection = self.tree.selection()
        if selection:
            item = self.tree.item(selection[0])
            medicine_name = item["values"][0]
            pyperclip.copy(medicine_name)
            self.update_status(f"Copied: {medicine_name}")
            messagebox.showinfo("Success", "Medicine copied successfully!")

    def toggle_dark_mode(self) -> None:
        new_mode = not self.settings.get_dark_mode()
        self.settings.set_dark_mode(new_mode)
        ctk.set_appearance_mode("dark" if new_mode else "light")
        self.dark_mode_var.set(new_mode)
        self.update_tree_style()
        # We need to re-display results to update colors
        if self.current_results:
            # Recreate a simple SearchResult just for redisplay
            dummy_result = SearchResult(
                medicines=self.current_results,
                matched_generic=None,
                matched_substitute=None,
                search_method=None
            )
            self.display_results(dummy_result)

    def update_history(self) -> None:
        for widget in self.history_frame.winfo_children():
            widget.destroy()
        
        history = self.settings.get_search_history()
        for i, item in enumerate(history):
            btn = ctk.CTkButton(
                self.history_frame,
                text=item,
                command=lambda q=item: self.search_from_history(q),
                anchor="w",
                fg_color="transparent",
                hover_color=("gray70", "gray30")
            )
            btn.grid(row=i, column=0, sticky="ew", padx=5, pady=2)

    def search_from_history(self, query: str) -> None:
        self.search_var.set(query)
        self.perform_search()

    def export_results(self) -> None:
        if not self.current_results:
            self.show_error("No results to export.")
            return
        
        export_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exports")
        os.makedirs(export_dir, exist_ok=True)
        
        file_path = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            filetypes=[
                ("Excel files", "*.xlsx"),
                ("CSV files", "*.csv"),
                ("All files", "*.*")
            ],
            initialdir=export_dir,
            title="Export Results"
        )
        
        if not file_path:
            return
        
        try:
            data = {
                "Medicine Name": [m.medicine_name for m in self.current_results],
                "Price": [m.price for m in self.current_results],
                "Pack Size": [m.pack_size for m in self.current_results]
            }
            df = pd.DataFrame(data)
            
            if file_path.endswith(".xlsx"):
                df.to_excel(file_path, index=False)
            else:
                df.to_csv(file_path, index=False)
            
            self.update_status(f"Exported to {os.path.basename(file_path)}")
            messagebox.showinfo("Success", "Results exported successfully!")
        except Exception as e:
            self.show_error(f"Export failed: {str(e)}")

    def sort_column(self, col: str, reverse: bool) -> None:
        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]
        items.sort(reverse=reverse)
        
        for index, (val, k) in enumerate(items):
            self.tree.move(k, "", index)
        
        self.tree.heading(col, command=lambda: self.sort_column(col, not reverse))

    def update_status(self, message: str) -> None:
        self.status_label.configure(text=message)

    def update_counts(self, custom_text: Optional[str] = None) -> None:
        if custom_text:
            self.counts_label.configure(text=custom_text)
        elif self.database:
            total_meds = self.database.get_total_medicines()
            total_generics = self.database.get_total_generics()
            result_count = len(self.current_results)
            self.counts_label.configure(
                text=f"Results: {result_count} | Total Medicines: {total_meds} | Total Generics: {total_generics}"
            )

    def show_error(self, message: str) -> None:
        messagebox.showerror("Error", message)
        self.update_status(f"Error: {message}")

    def run(self) -> None:
        self.root.mainloop()


def main():
    try:
        app = MedicineApp()
        app.run()
    except Exception as e:
        messagebox.showerror("Fatal Error", f"Application failed to start: {str(e)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
