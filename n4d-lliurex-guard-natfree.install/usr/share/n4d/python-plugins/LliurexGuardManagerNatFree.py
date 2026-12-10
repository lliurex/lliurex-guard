#!/usr/bin/python3 
import os
import copy
import json
import codecs
import grp
import pwd
import shutil
import ssl
import subprocess
import pyinotify
import time
from os import listdir
from os.path import isfile,isdir,join
from pathlib import Path
import n4d.server.core as n4dcore
import n4d.responses


class _FileEventHandler(pyinotify.ProcessEvent):
	
	def __init__(self, target_name, callback):
		
		super().__init__()
		self.target_name = target_name
		self.callback = callback
		
	#def __init__
		
	def process_IN_CLOSE_WRITE(self, event):
		if event.name == self.target_name:
			self.callback()
			
	#def process_IN_CLOSE_WRITE
			
	def process_IN_MOVED_TO(self, event):
		if event.name == self.target_name:
			self.callback()
			
	#def process_IN_MOVED_TO
			
#class _FileEventHandler

class LliurexGuardManagerNatFree:

	def __init__(self):

		self.core = n4dcore.Core.get_core()
		self.conf_dir = Path("/etc/lliurex-guard-natfree")
		self.default_whithelist_dir = Path("/usr/share/lliurex-guard-natfree/whitelists")
		self.standalone_mode_file_path = Path("/etc/dnsmasq.d/lliurex-guard.conf")
		self.blacklist_dir = self.conf_dir / "blacklist"
		self.blacklist_disable_dir = self.conf_dir / "blacklist.d"
		self.blacklist_redirection = "127.0.0.5"
		self.blacklist_redirection_old = "169.254.254.254"
		self.whitelist_dir = self.conf_dir / "whitelist"
		self.whitelist_disable_dir = self.conf_dir / "whitelist.d"
		self.whitelist_redirection = "server=/"
		self.list_tmpfile = []
		self.shared_folder = Path("/var/www/lliurex-guard-natfree")
		self.resolvconf_path = Path("/etc/systemd/resolved.conf.d/lliurex-dnsmasq.conf")
		self.network_plugin_path = Path("/usr/share/n4d/python-plugins/NetworkManager")
		self._notifier = None
		self.target_file = "/run/n4d/clients/clients.json"
	
		#def __init__

	def startup(self,options):

		if self._is_server():
			self._remove_standalone_config()
			if self._create_guardmode_conf_dir():
				self._sync_default_whitelist()
				self._startup()
				self._start_file_watcher()

	#def startup

	def _startup(self):

		self.internal_variable = self.core.get_variable("LLIUREXGUARD_NATFREE").get('return',None)

		if self.internal_variable is None:
			try:
				self._initialize_variable()
				self.core.set_variable("LLIUREXGUARD_NATFREE",self.internal_variable)
			except Exception as e:
				print(str(e))

	#def _starup
	
	def _start_file_watcher(self):
		
		if self._notifier is not None and self._notifier.is_alive():
			return
			
		watch_dir = os.path.dirname(self.target_file)
		target_name = os.path.basename(self.target_file)
		
		if not os.path.exists(watch_dir):
			return
			
		wm = pyinotify.WatchManager()
		mask = pyinotify.IN_CLOSE_WRITE | pyinotify.IN_MOVED_TO
		handler = _FileEventHandler(target_name, self._on_target_file_changed)
		
		self._notifier = pyinotify.ThreadedNotifier(wm, handler)
		self._notifier.daemon = True
		self._notifier.start()
		
		wm.add_watch(watch_dir, mask, rec=False)
		
	#def start_file_watcher
		
	def _on_target_file_changed(self):
		
		try:
			self.core.variables_manager._notify_changes("LLIUREXGUARD_NATFREE", self.internal_variable)
		except Exception as e:
			print(f"[LliurexGuardManagerNatFree]: on_target_file_changed error: {e}")
	
	#def _on_target_file_changed
	
	def read_guardmode(self):
		
		try:
			self.guardMode = self.internal_variable.get("mode")
			self._set_variables()
			result = {'status': True, 'msg': "Guard Mode read successfully", 'data': self.guardMode}
			return n4d.responses.build_successful_call_response(result)
	
		except Exception as e:
			print(f"[LliurexGuardManagerNatFree]: Unable to read Guard Mode: {e}")
			result = {'status': False, 'msg':"Unable to read Guard Mode", 'data': str(e)}
			return n4d.responses.build_successful_call_response(result)
	
	#def read_guard_mode
	
	def _set_variables(self):

		mapping = {
			"BlackMode": (self.blacklist_dir, self.blacklist_disable_dir, self.blacklist_redirection),
			"WhiteMode": (self.whitelist_dir, self.whitelist_disable_dir, self.whitelist_redirection)
		}

		default_values = (Path(""), Path(""), Path(""))

		self.active_path, self.disable_path, self.redirection = mapping.get(self.guardMode, default_values)
	
	#def _set_variables

	def change_guardmode(self, mode_to_set:str):

		variable = copy.deepcopy(self.internal_variable)
		variable["mode"] = mode_to_set
		active_list = []

		try:
			self.shared_folder.mkdir(parents=False, exist_ok=True)
			index_file = self.shared_folder / "index.html"
			index_file.touch()

			for file in self.shared_folder.iterdir():
				if file.is_file() and file.name != "index.html":
					file.unlink()

			if mode_to_set in ("BlackMode", "WhiteMode"):
				list_folder = self.blacklist_dir if mode_to_set == "BlackMode" else self.whitelist_dir

				if list_folder.exists():
					for file in list_folder.iterdir():
						if file.is_file():
							active_list.append(file.name)
							shutil.copy2(file, self.shared_folder / file.name)

			variable["list_to_config"] = active_list
			variable["timestamp"] = time.time()
			self.internal_variable = copy.deepcopy(variable)

			self.core.set_variable("LLIUREXGUARD_NATFREE", variable)
			
			result = {'status': True, 'msg': "Changed LliureX Guard Mode successfully", 'data': ''}
			return n4d.responses.build_successful_call_response(result)

		except Exception as e:
			print(f"[LliurexGuardManagerNatFree]: Error changing Guard Mode: {e}")
			result = {'status': False, 'msg': "Unable to change Guard Mode", 'data': str(e)}	
			return n4d.responses.build_successful_call_response(result)

	#def change_guardmode
	
	def read_guardmode_headers(self):

		list_config = {}

		active_list = self._read_list_headers(self.active_path)

		if not active_list.get('status'):
			return n4d.responses.build_successful_call_response(active_list)

		disable_list = self._read_list_headers(self.disable_path)

		if not disable_list.get('status'):
			return n4d.responses.build_successful_call_response(disable_list)

		combined_data = active_list.get('data', []) + disable_list.get('data', [])

		for count, item in enumerate(combined_data, start=1):
			list_config[str(count)] = item

		result = {
			'status': True, 
			'msg': f'Reading {self.guardMode} successfully', 
			'data': list_config
		}	

		return n4d.responses.build_successful_call_response(result)

	#def read_guardmode_headers

	def read_guardmode_list(self, listId:str, active:bool):

		path_dir = self.active_path if active else self.disable_path
		alt_dir = self.disable_path if active else self.active_path

		filename = f"{listId}.list"
		target_file = path_dir / filename

		try:
			if not target_file.exists():
				target_file = alt_dir / filename

			if target_file.exists():
				content = []
				count_lines = 0

				lines = target_file.read_text(encoding="utf-8").splitlines()

				for line in lines:
					line = line.strip()
					if not line or "NAME" in line or "DESCRIPTION" in line:
						continue

					if self.redirection in line or self.blacklist_redirection_old in line:
						if self.guardMode == "BlackMode":
							if "address=/" in line:
								if self.blacklist_redirection_old in line:
									tmp_redirection = self.blacklist_redirection_old
								else:
									tmp_redirection = self.redirection
								
								domain = line.split("address=/")[1].split(f"/{tmp_redirection}")[0]
								content.append(f"{domain}\n")
								count_lines += 1
						else:
							parts = line.split(self.redirection)
							if len(parts) > 1:
								domain = parts[1].split("/")[0]
								tmp_line = f"{domain}\n"

								if tmp_line not in content:
									content.append(tmp_line)
									count_lines += 1
					
				result = {'status': True, 'msg': "Read content list successfully", 'data': [content, count_lines]}
				
			else:
				result = {'status': False, 'msg': "Unable to read content list. The file does not exist", 'data': "The file does not exist"}

			return n4d.responses.build_successful_call_response(result)

		except Exception as e:
			print(f"[LliurexGuardManagerNatFreeClient]: Unable to read content list: {e}")
			result = {'status': False, 'msg': "Unable to read content list", 'data': str(e)}
			return n4d.responses.build_successful_call_response(result)
	
	#def read_guardmode_list

	def remove_guardmode_list(self, list_to_manage:list) :

		active_dir = self.active_path
		disable_dir = self.disable_path

		try:
			for item in list_to_manage:
				filename = f"{item}.list"
				if filename.startswith("llxdefault_"):
					continue

				active_file = active_dir / filename
				disable_file = disable_dir / filename

				if active_file.exists():
					active_file.unlink()
				elif disable_file.exists():
					disable_file.unlink()

			ret = self.change_guardmode(self.guardMode)
			
			if not ret.get("status"):
				return n4d.responses.build_successful_call_response(ret.get("return"))

			result = {'status': True, 'msg': "list_to_manage removed successfully"}
			return n4d.responses.build_successful_call_response(result)      
		
		except Exception as e:
			print(f"[LliurexGuardManagerNatFreeClient]: Error removing list_to_manage: {e}")
			result = {'status': False, 'msg': "Error removing list_to_manage", 'data': str(e)}      
			return n4d.responses.build_successful_call_response(result)

	#def remove_guardmode_list
	
	def activate_guardmode_list(self, list_to_manage:list):

		result = self._move_guardmode_list(list_to_manage, self.active_path, self.disable_path)

		if result.get('status'):
			result = {'status': True, 'msg': "list_to_manage activated successfully"}
			ret = self.change_guardmode(self.guardMode)
			final_response = result if ret.get("status") else ret.get("return")
			return n4d.responses.build_successful_call_response(final_response)
		else:
			return n4d.responses.build_successful_call_response(result)
	
	#def activate_guardmode_list
	
	def deactivate_guardmode_list(self, list_to_manage:list):

		result = self._move_guardmode_list(list_to_manage, self.disable_path, self.active_path)

		if result.get('status'):
			result = {'status': True, 'msg': "list_to_manage deactivated successfully"}
			ret = self.change_guardmode(self.guardMode)
			final_response = result if ret.get("status") else ret.get("return")
			return n4d.responses.build_successful_call_response(final_response)
		else:
			return n4d.responses.build_successful_call_response(result)

	#def deactivate_guardmode_list

	def update_default_whitelists (self):

		self._sync_default_whitelist()
		return n4d.responses.build_successful_call_response()

	#def update_default_whitelists
	
	def _initialize_variable(self):
		
		self.internal_variable = {
			"mode": "DisableMode",
			"list_to_config": [],
			"timestamp": time.tine()
		}
		
	#def _initialize_variable

	def _create_guardmode_conf_dir(self):

		directories = [
			self.conf_dir,
			self.blacklist_dir,
			self.blacklist_disable_dir,
			self.whitelist_dir,
			self.whitelist_disable_dir,
			self.shared_folder
		]

		try:
			for directory in directories:
				directory.mkdir(parents=True, exist_ok=True)

			if self.shared_folder.exists():
				index_file = self.shared_folder / "index.html"
				index_file.touch()

			return True 
		except OSError as e:
			print(f"[LliurexGuardManagerNatFreeClient]: Error creating guardmode configuration directories: {e}")
			return False

	#def _create_guardmode_conf_dir

	def _sync_default_whitelist(self):

		if not self.default_whithelist_dir.is_dir():
			return

		valid_files = set()
		target_dirs = (
			self.whitelist_dir,
			self.whitelist_disable_dir,
			self.shared_folder
		)

		for list_file in self.default_whithelist_dir.iterdir():

			if not list_file.is_file():
				continue

			file_name = list_file.name
			valid_files.add(file_name)

			active_whitelist = self.whitelist_dir / file_name
			shared_list = self.shared_folder / file_name

			if active_whitelist.exists():
				shutil.copy2(list_file, active_whitelist)
				if self.shared_folder.is_dir() and shared_list.exists():
					shutil.copy2(list_file, shared_list)
			else:
				shutil.copy2(list_file, self.whitelist_disable_dir / file_name)

		for directory in target_dirs:
			if not directory.is_dir():
				continue

			for target_file in directory.iterdir():
				if (
					target_file.is_file()
					and target_file.name.startswith("llxdefault_")
					and target_file.name not in valid_files
				):
					target_file.unlink()


	#def _sync_default_whitelist

	def _is_server(self):

		try:
			result = subprocess.run(
				['lliurex-version', '-v'],
				stdout=subprocess.PIPE,
				stderr=subprocess.PIPE,
				text=True,
				check=True
			)

			flavours = [x.strip() for x in result.stdout.split(',') if x.strip()]

			return any('adi' in item or 'pro' in item for item in flavours)
		except (subprocess.CalledProcessError, FileNotFoundError) as e:
			print(f"[LliurexGuardManagerNatFree]: Error checking LliureX version: {e}")
			return False
	
	#def _is_server
	
	def _read_list_headers(self, folder):

		files_headers = []

		try:
			if folder.exists():
				for file_path in folder.iterdir():
					if file_path.is_file() and file_path.suffix == '.list':
						tmp = {
							"id": file_path.stem,
							"active": folder not in (self.blacklist_disable_dir, self.whitelist_disable_dir),
							"name": {},
							"description": {},
							"lines": 0,
							"readOnly": True if file_path.stem.startswith("llxdefault_") else False	
						}

						lines = file_path.read_text(encoding="utf-8").splitlines()
						match_count = 0

						for line in lines:
							line = line.strip()
							if "NAME[es]:" in line:
								tmp["name"]["es"] = line.split(":", 1)[1].strip()
								match_count += 1
							elif "NAME[ca@valencia]:" in line:
								tmp["name"]["ca@valencia"] = line.split(":", 1)[1].strip()
								match_count += 1
							elif "NAME:" in line:
								tmp["name"]["default"] = line.split(":", 1)[1].strip()
								match_count += 1								
							elif "DESCRIPTION[es]:" in line:
								tmp["description"]["es"] = line.split(":", 1)[1].strip()
								match_count += 1
							elif "DESCRIPTION[ca@valencia]:" in line:
								tmp["description"]["ca@valencia"] = line.split(":", 1)[1].strip()
								match_count += 1
							elif "DESCRIPTION:" in line:
								tmp["description"]["default"] = line.split(":", 1)[1].strip()
								match_count += 1
							else:
								break
							if match_count >= 2:
								tmp["lines"] = max(0, len(lines) - match_count)
						
						files_headers.append(tmp)
			
			return {'status': True, 'msg': "list_to_manage read successfully", 'data': files_headers}

		except Exception as e: 
			print(f"[LliurexGuardManagerNatFree]: Error reading list_to_manage: {e}")
			return {'status': False, 'msg': "Unable to read list_to_manage", 'data': str(e)}

  	#def _read_list_headers

	def _move_guardmode_list(self, list_to_manage, dest_path, orig_path):
		
		dest_dir = dest_path
		orig_dir = orig_path

		try:
			for item in list_to_manage:
				item_id = item.get("id")
				tmp_file_str = item.get("tmpfile", "")

				dest_file = dest_dir / f"{item_id}.list"
				orig_file = orig_dir / f"{item_id}.list"

				if tmp_file_str != "":
					tmp_file = Path(tmp_file_str)

					result_format = self._format_guardmode_list(item)

					if result_format.get('status'):
						shutil.copy2(tmp_file, dest_file)
						dest_file.chmod(0o644)
						self.list_tmpfile.append(tmp_file_str)

						if orig_file.exists():
							orig_file.unlink()
					else:
						return result_format    
				else:
					if orig_file.exists():
						shutil.copy2(orig_file, dest_file)			
						orig_file.unlink()

			return {'status': True, 'msg': ""}

		except Exception as e:
			print(f"[LliurexGuardManagerNatFree]: Error copying list: {e}")
			return {'status': False, 'msg': "Error copying list", 'data': str(e)}
	
	#def _move_guardmode_list

	def _format_guardmode_list(self, item: dict):

		try:
			tmp_file = Path(item["tmpfile"])
			if tmp_file.exists():
				lines = tmp_file.read_text(encoding="utf-8").splitlines()
				stat_info = tmp_file.stat()
				orig_uid = stat_info.st_uid
				orig_gid = stat_info.st_gid
				try:
					os.chown(tmp_file, 0, 0)
				except OSError as e:
					print(f"[LliurexGuardManagerNatFree]: Warning, could not chown to root: {e}")

				output_lines = [
					f"#NAME:{item.get('name').get('default')}",
					f"#DESCRIPTION:{item.get('description').get('default')}"
					]

				for line in lines:
					line = line.strip()
					if not line:
						continue

					if self.redirection in line:
						output_lines.append(line)
					else:
						line = line.removeprefix("https://").removeprefix("http://")
						if len(line.split("/")) == 1:
							if self.guardMode == "BlackMode":
								output_lines.append(f"address=/{line}/{self.redirection}")
							else:
								output_lines.append(f"{self.redirection}{line}")
				tmp_file.write_text("\n".join(output_lines) + "\n", encoding="utf-8")
				try:
					os.chown(tmp_file, orig_uid, orig_gid)
				except OSError as e:
					print(f"[LliurexGuardManagerNatFree]: Error restoring original permissions: {e}")

			return {'status': True, 'msg': 'List formatted successfully'}

		except Exception as e:
			print(f"[LliurexGuardManagerNatFree]: Error formatting the list: {e}")
			return {'status': False, 'msg': 'Error formatting the list', 'data': str(e)}
	
	#def _format_guardmode_list

	def _remove_standalone_config(self):

		if not self.standalone_mode_file_path.exists():
			return

		if not self._disable_dnsmasq_service():
			return

		try:
			self.standalone_mode_file_path.unlink()
		except OSError:
			pass

	#def _remove_standalone_config

	def _disable_dnsmasq_service(self):

		try:
			is_active = (
				subprocess.run(["systemctl","is-active","dnsmasq"],
					stdout=subprocess.PIPE,
					stderr=subprocess.PIPE,
					text=True,
				).returncode
				==0
			)

			if is_active:
				subprocess.run(["systemctl","stop","dnsmasq"],check=True)

			is_enable = (
				subprocess.run(["systemctl","is-enabled","dnsmasq"],
					stdout=subprocess.PIPE,
					stderr=subprocess.PIPE,
					text=True,
				).returncode
				==0
			)

			if is_enable:
				subprocess.run(["systemctl","disable","dnsmasq"],check=True)

			self._manage_resolvconf()
			return True

		except subprocess.CalledProcessError as e:
			print(f"[LliurexGuardManagerNatFree]: Error disabling Dnsmasq. Details{e}")
			return False

	#def _disable_dnsmasq_service

	def _manage_resolvconf(self):

		if self.resolvconf_path.exists():
			try:
				self.resolvconf_path.unlink()
			except OSError:
				pass

			subprocess.run(['systemctl', 'restart', 'systemd-resolved'], check=True)

	#def _manage_resolvconf

#class LliurexGuardManagerNatFree
