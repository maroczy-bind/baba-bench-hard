-- Baba Is You native benchmark bridge for the Linux Version 481d build.
--
-- Install this file as:
--   <game root>/Data/Lua/biy_bench.lua
--
-- The embedded Lua runtime intentionally does not expose the standard `io` or
-- `os` libraries.  The bridge therefore uses the game's documented
-- MF_setfile/MF_read/MF_store INI interface for IPC, driven by
-- `biy_hard50.native`.

local BRIDGE_PROTOCOL = "biy-native-bridge/1"
local STATE_SCHEMA = "biy-native-state/1"

local config = {
  session_id = "default",
  command_file_prefix = "biy_bench_runtime/commands/command-",
  event_file_prefix = "biy_bench_runtime/events/event-",
  heartbeat_file = "biy_bench_runtime/heartbeat.ini",
  poll_every_frames = 2,
  heartbeat_every_frames = 60,
  settle_frames_after_step = 46,
}

local function merge_config(candidate)
  if type(candidate) ~= "table" then
    return
  end

  for key,default_value in pairs(config) do
    local value = candidate[key]
    if type(value) == type(default_value) then
      config[key] = value
    end
  end
end

local config_chunk,config_load_error = loadfile("biy_bench_config.lua")
if config_chunk ~= nil then
  local ok,candidate = pcall(config_chunk)
  if ok then
    merge_config(candidate)
  else
    print("BIY_BENCH config execution failed: " .. tostring(candidate))
  end
elseif config_load_error ~= nil then
  print("BIY_BENCH using default config: " .. tostring(config_load_error))
end

config.poll_every_frames = math.max(1, math.floor(config.poll_every_frames))
config.heartbeat_every_frames = math.max(
  config.poll_every_frames,
  math.floor(config.heartbeat_every_frames)
)
config.settle_frames_after_step = math.max(
  0,
  math.floor(config.settle_frames_after_step)
)

local frame = 0
local event_sequence = 0
local heartbeat_sequence = 0
local last_request_sequence = 0
local turn = 0
local won = false
local last_seen_level_to_convert = nil
local initialized = false
local polling = false
local pending_step = nil
local completed_step = nil
local pending_load = nil
local pending_reset = nil
local pending_select = nil
local pending_visual_capture = nil
local visual_capture_armed = false
local visual_capture_rule_update_seen = false
local visual_capture_original_rule_effect = 0
local visual_capture_world = ""
local visual_capture_level = ""
local visual_capture_removed_bloom_count = 0
local visual_capture_hook_error = nil
local awaiting_level_ready = false
local level_ready_request = nil
local level_ready_stable_frames = 0
local visual_capture_stable_frames = 0
local next_request_frame = 0

-- Version 481d starts a retail first-launch controller in the tutorial level.
-- A direct changelevel() does not destroy that Data_ending object: without an
-- explicit benchmark boundary it continues dointro() inside the requested
-- puzzle, mutating render positions and consuming RNG before eventually
-- touching level-specific metadata.  Retain the native handler until the
-- first direct LOAD, then suppress only this intro callback.  The ending()
-- and allisdone() handlers remain untouched.
local retail_dointro = dointro
local observed_introdata_id = nil
local guarded_introdata_id = nil
local intro_guard_active = false
local intro_guard_error = nil

local function benchmark_dointro(introdataid)
  observed_introdata_id = introdataid

  if intro_guard_active then
    if tostring(introdataid) ~= tostring(guarded_introdata_id) then
      if intro_guard_error == nil then
        intro_guard_error = "native intro callback changed Data_ending object: "
          .. tostring(guarded_introdata_id)
          .. " -> "
          .. tostring(introdataid)
      end
    end
    -- Fail closed: once a direct benchmark LOAD has neutralized the retail
    -- intro, never let that controller resume behind target-level actions.
    return
  end

  return retail_dointro(introdataid)
end

if type(retail_dointro) == "function" then
  dointro = benchmark_dointro
end

local function json_escape(value)
  local replacements = {
    ['"'] = '\\"',
    ['\\'] = '\\\\',
    ['\b'] = '\\b',
    ['\f'] = '\\f',
    ['\n'] = '\\n',
    ['\r'] = '\\r',
    ['\t'] = '\\t',
  }

  return (string.gsub(value, '[%z\1-\31\\"]', function(character)
    local replacement = replacements[character]
    if replacement ~= nil then
      return replacement
    end
    return string.format("\\u%04x", string.byte(character))
  end))
end

local function table_is_array(value)
  local maximum = 0
  local count = 0

  for key,_ in pairs(value) do
    if type(key) ~= "number" or key < 1 or key ~= math.floor(key) then
      return false,0
    end
    maximum = math.max(maximum, key)
    count = count + 1
  end

  if maximum ~= count then
    return false,0
  end

  return true,maximum
end

local function json_encode(value)
  local value_type = type(value)

  if value_type == "nil" then
    return "null"
  elseif value_type == "boolean" then
    return value and "true" or "false"
  elseif value_type == "number" then
    if value ~= value or value == math.huge or value == -math.huge then
      return "null"
    end
    return tostring(value)
  elseif value_type == "string" then
    return '"' .. json_escape(value) .. '"'
  elseif value_type ~= "table" then
    return '"' .. json_escape(tostring(value)) .. '"'
  end

  local is_array,length = table_is_array(value)
  local encoded = {}

  if is_array then
    for index=1,length do
      table.insert(encoded, json_encode(value[index]))
    end
    return "[" .. table.concat(encoded, ",") .. "]"
  end

  local keys = {}
  for key,_ in pairs(value) do
    table.insert(keys, tostring(key))
  end
  table.sort(keys)

  for _,key in ipairs(keys) do
    table.insert(
      encoded,
      '"' .. json_escape(key) .. '":' .. json_encode(value[key])
    )
  end

  return "{" .. table.concat(encoded, ",") .. "}"
end

local function safe_string(object,index)
  if object == nil or object.strings == nil then
    return ""
  end
  return tostring(object.strings[index] or "")
end

local function safe_number(object,index)
  if object == nil or object.values == nil then
    return 0
  end
  return tonumber(object.values[index]) or 0
end

local function safe_flag(object,index)
  if object == nil or object.flags == nil then
    return false
  end
  return object.flags[index] == true
end

local function current_world()
  if generaldata == nil or generaldata.strings == nil then
    return ""
  end
  return tostring(generaldata.strings[WORLD] or "")
end

local function current_level()
  if generaldata == nil or generaldata.strings == nil then
    return ""
  end
  return tostring(generaldata.strings[CURRLEVEL] or "")
end

local function clear_completed_step()
  completed_step = nil
end

local function remember_completed_step(request)
  if request == nil then
    clear_completed_step()
    return
  end

  completed_step = {
    request = request,
    frame = frame,
    world = current_world(),
    level = current_level(),
  }
end

local function step_request_for_win()
  if pending_step ~= nil then
    return pending_step
  end

  if completed_step == nil
      or completed_step.frame ~= frame
      or completed_step.world ~= current_world()
      or completed_step.level ~= current_level() then
    return nil
  end

  return completed_step.request
end

local function current_menu()
  if editor == nil or editor.strings == nil then
    return ""
  end
  return tostring(editor.strings[MENU] or "")
end

local function is_in_level()
  return current_menu() == "ingame"
    and generaldata ~= nil
    and generaldata.values ~= nil
    and tonumber(generaldata.values[MODE]) == 0
end

local function native_level_metadata_file()
  local world = current_world()
  local level = current_level()

  if string.len(world) > 0 and string.len(level) > 0 then
    local candidate = "Data/Worlds/" .. world .. "/" .. level .. ".ld"
    if MF_findfile(candidate) then
      return candidate
    end
  end

  return "Data/map0.m"
end

local function with_level_storage(path,callback)
  local restore_path = native_level_metadata_file()
  MF_setfile("level", path)
  local ok,result = pcall(callback)
  MF_setfile("level", restore_path)
  return ok,result
end

local function request_ref(request)
  if request == nil then
    return nil
  end
  return {
    seq = request.seq,
    id = request.id,
  }
end

local function event_envelope(event_type,payload,request)
  return {
    protocol = BRIDGE_PROTOCOL,
    session = config.session_id,
    event_seq = event_sequence,
    frame = frame,
    game_version = tostring(MF_getversion()),
    type = event_type,
    request = request_ref(request),
    world = current_world(),
    level = current_level(),
    payload = payload or {},
  }
end

local function emit(event_type,payload,request)
  event_sequence = event_sequence + 1
  local envelope = event_envelope(event_type, payload, request)
  local event_path = config.event_file_prefix
    .. string.format("%09d", event_sequence)
    .. ".ini"
  local encoded = json_encode(envelope)

  local ok,result = with_level_storage(event_path, function()
    MF_store("level", "event", "json", encoded)
    -- `complete` is deliberately written last.  Readers must ignore an event
    -- file until this marker equals event_seq in the JSON envelope.
    MF_store("level", "event", "complete", tostring(event_sequence))
  end)

  if not ok then
    print("BIY_BENCH failed to write event: " .. tostring(result))
  end
end

local function heartbeat_payload()
  local native_status = {}
  if generaldata ~= nil and generaldata.values ~= nil then
    native_status.ignore = tonumber(generaldata.values[IGNORE])
    native_status.update = tonumber(generaldata.values[UPDATE])
  end
  if generaldata3 ~= nil and generaldata3.values ~= nil then
    native_status.transition_going =
      tonumber(generaldata3.values[TRANSITIONGOING])
    native_status.restart_going = tonumber(generaldata3.values[RESTARTGOING])
  end

  return {
    protocol = BRIDGE_PROTOCOL,
    session = config.session_id,
    heartbeat_seq = heartbeat_sequence,
    frame = frame,
    game_version = tostring(MF_getversion()),
    world = current_world(),
    level = current_level(),
    menu = current_menu(),
    in_level = is_in_level(),
    native_status = native_status,
    pending = {
      step = pending_step ~= nil,
      load = pending_load ~= nil,
      reset = pending_reset ~= nil,
      select = pending_select ~= nil,
    },
  }
end

local function write_heartbeat()
  heartbeat_sequence = heartbeat_sequence + 1
  local encoded = json_encode(heartbeat_payload())

  local ok,result = with_level_storage(config.heartbeat_file, function()
    MF_store("level", "heartbeat", "json", encoded)
    MF_store(
      "level",
      "heartbeat",
      "complete",
      tostring(heartbeat_sequence)
    )
  end)

  if not ok then
    print("BIY_BENCH failed to write heartbeat: " .. tostring(result))
  end
end

local function format_fixed(value)
  if type(value) == "number" then
    return string.format("%.17g", value)
  end
  return tostring(value or "")
end

local function unit_record(fixed)
  local ok,unit = pcall(mmf.newObject, fixed)
  if not ok or unit == nil then
    return nil
  end

  return {
    fixed = format_fixed(unit.fixed or fixed),
    id = safe_number(unit, ID),
    name = safe_string(unit, UNITNAME),
    raw_name = safe_string(unit, NAME),
    unit_type = safe_string(unit, UNITTYPE),
    type = safe_number(unit, TYPE),
    x = safe_number(unit, XPOS),
    y = safe_number(unit, YPOS),
    dir = safe_number(unit, DIR),
    float = safe_number(unit, FLOAT),
    z_layer = safe_number(unit, ZLAYER),
    level_file = safe_string(unit, U_LEVELFILE),
    level_name = safe_string(unit, U_LEVELNAME),
    dead = safe_flag(unit, DEAD),
    converted = safe_flag(unit, CONVERTED),
    meta = safe_flag(unit, META),
    visible = unit.visible == true,
    class_name = tostring(unit.className or ""),
  }
end

local function compare_units(left,right)
  local keys = {
    "y",
    "x",
    "name",
    "unit_type",
    "type",
    "dir",
    "id",
    "fixed",
  }

  for _,key in ipairs(keys) do
    local left_value = left[key]
    local right_value = right[key]

    if left_value ~= right_value then
      if type(left_value) == "number" and type(right_value) == "number" then
        return left_value < right_value
      end
      return tostring(left_value) < tostring(right_value)
    end
  end

  return false
end

local function rules_snapshot()
  local records = {}

  if type(visualfeatures) ~= "table" then
    return records
  end

  for _,feature in ipairs(visualfeatures) do
    if type(feature) == "table" and type(feature[1]) == "table" then
      local base = feature[1]
      local conditions = {}
      local source_ids = {}
      local tags = {}

      if type(feature[2]) == "table" then
        for _,condition in ipairs(feature[2]) do
          if type(condition) == "table" then
            local arguments = {}
            if type(condition[2]) == "table" then
              for _,argument in ipairs(condition[2]) do
                table.insert(arguments, tostring(argument))
              end
            end
            table.insert(conditions, {
              name = tostring(condition[1] or ""),
              arguments = arguments,
            })
          end
        end
      end

      if type(feature[3]) == "table" then
        for _,id_group in ipairs(feature[3]) do
          local group = {}
          if type(id_group) == "table" then
            for _,id in ipairs(id_group) do
              table.insert(group, tostring(id))
            end
          end
          table.insert(source_ids, group)
        end
      end

      if type(feature[4]) == "table" then
        for _,tag in ipairs(feature[4]) do
          table.insert(tags, tostring(tag))
        end
      end

      table.insert(records, {
        subject = tostring(base[1] or ""),
        verb = tostring(base[2] or ""),
        object = tostring(base[3] or ""),
        conditions = conditions,
        source_ids = source_ids,
        tags = tags,
      })
    end
  end

  table.sort(records, function(left,right)
    return json_encode(left) < json_encode(right)
  end)

  return records
end

local function snapshot()
  local records = {}
  local fixed_units = {}
  local ok,result = pcall(MF_getunits)
  if ok and type(result) == "table" then
    fixed_units = result
  end

  for _,fixed in ipairs(fixed_units) do
    local record = unit_record(fixed)
    if record ~= nil
        and record.id > 0
        and record.dead == false
        and string.len(record.name) > 0 then
      table.insert(records, record)
    end
  end

  table.sort(records, compare_units)

  local width = tonumber(roomsizex) or 0
  local height = tonumber(roomsizey) or 0
  if generaldata ~= nil and generaldata.values ~= nil then
    width = tonumber(generaldata.values[ROOMSIZEX]) or width
    height = tonumber(generaldata.values[ROOMSIZEY]) or height
  end

  local native_total = #records
  local count_ok,count_result = pcall(MF_totalunitcount)
  if count_ok then
    native_total = tonumber(count_result) or native_total
  end

  return {
    schema = STATE_SCHEMA,
    world = current_world(),
    level = current_level(),
    width = width,
    height = height,
    turn = turn,
    won = won,
    in_level = is_in_level(),
    live_unit_count = #records,
    native_total_unit_count = native_total,
    units = records,
    rules = rules_snapshot(),
  }
end

local function level_is_stable()
  return is_in_level()
    and generaldata ~= nil
    and generaldata.values ~= nil
    and generaldata3 ~= nil
    and generaldata3.values ~= nil
    and tonumber(generaldata.values[IGNORE]) == 0
    and tonumber(generaldata.values[UPDATE]) == 0
    and tonumber(generaldata3.values[TRANSITIONGOING]) == 0
    and tonumber(generaldata3.values[RESTARTGOING]) == 0
end

local function control_icon_count()
  if type(MF_getbuttongroup) ~= "function" then
    return nil,"MF_getbuttongroup is unavailable"
  end

  local ok,buttons = pcall(MF_getbuttongroup, "KeyConfigButton")
  if not ok or type(buttons) ~= "table" then
    return nil,"could not enumerate native control icons"
  end

  local count = 0
  for _,fixed in ipairs(buttons) do
    local object_ok,object = pcall(mmf.newObject, fixed)
    if object_ok and object ~= nil and object.className == "ControlIcon" then
      count = count + 1
    end
  end
  return count,nil
end

local function special_object_class_counts()
  if type(MF_getlist_special) ~= "function" then
    return nil,"MF_getlist_special is unavailable"
  end

  local ok,objects = pcall(MF_getlist_special, "")
  if not ok or type(objects) ~= "table" then
    return nil,"could not enumerate native special objects"
  end

  local counts = {}
  for _,fixed in ipairs(objects) do
    local object_ok,object = pcall(mmf.newObject, fixed)
    if object_ok and object ~= nil then
      local class_name = tostring(object.className or "<unknown>")
      counts[class_name] = (counts[class_name] or 0) + 1
    end
  end
  return counts,nil
end

local function clear_visual_rule_bloom()
  if type(MF_getlist_special) ~= "function"
      or type(MF_cleanspecialremove) ~= "function" then
    return nil,"native special-object cleanup functions are unavailable"
  end

  local ok,objects = pcall(MF_getlist_special, "")
  if not ok or type(objects) ~= "table" then
    return nil,"could not enumerate native special objects"
  end

  local removed = 0
  local cleanup_ok,cleanup_error = pcall(function()
    for _,fixed in ipairs(objects) do
      local object_ok,object = pcall(mmf.newObject, fixed)
      if object_ok and object ~= nil
          and (object.className == "Flower_center"
            or object.className == "Flower_petal") then
        MF_cleanspecialremove(fixed)
        removed = removed + 1
      end
    end
  end)
  if not cleanup_ok then
    return nil,tostring(cleanup_error)
  end

  local counts,count_error = special_object_class_counts()
  if counts == nil then
    return nil,count_error
  end
  local remaining = (counts.Flower_center or 0) + (counts.Flower_petal or 0)
  if remaining ~= 0 then
    return nil,"native rule-bloom objects remain after cleanup: "
      .. tostring(remaining)
  end
  return removed,nil
end

local function clear_visual_capture_artifacts()
  if type(MF_letterclear) ~= "function"
      or type(MF_clearcontrolicons) ~= "function" then
    return false,"native control-hint cleanup functions are unavailable"
  end
  if generaldata5 == nil
      or generaldata5.values == nil
      or LEVEL_DISABLERULEEFFECT == nil
      or generaldata3 == nil
      or generaldata3.values == nil
      or IDLETIME == nil then
    return false,"native rule-effect capture control is unavailable"
  end

  local ok,cleanup_error = pcall(function()
    -- The retail loader renders [specials] `controls,...` labels into this
    -- dedicated letter group and their button glyphs as ControlIcon objects.
    -- They are user-interface instructions rather than puzzle entities.
    MF_letterclear("InGame")
    MF_clearcontrolicons(0)
    -- The authored rule-effect flag gates the one-shot particle/sound branch
    -- in rules.lua; rule parsing and puzzle state do not depend on it.
    generaldata5.values[LEVEL_DISABLERULEEFFECT] = 1
    -- Version 481d's staggered rule-word flower/zoom cycle is driven by the
    -- idle timer. Pinning its clean phase prevents both the Flower_* cluster
    -- and the intermediate whole-board distortion.
    generaldata3.values[IDLETIME] = 0
  end)
  if not ok then
    return false,tostring(cleanup_error)
  end

  local count,count_error = control_icon_count()
  if count == nil then
    return false,count_error
  end
  if count ~= 0 then
    return false,"native control icons remain after cleanup: " .. tostring(count)
  end
  local bloom_removed,bloom_error = clear_visual_rule_bloom()
  if bloom_removed == nil then
    return false,bloom_error
  end
  return true,nil,bloom_removed
end

local function disarm_visual_capture()
  local original_rule_effect = visual_capture_original_rule_effect
  local restored = false
  if visual_capture_armed
      and generaldata5 ~= nil
      and generaldata5.values ~= nil
      and LEVEL_DISABLERULEEFFECT ~= nil then
    generaldata5.values[LEVEL_DISABLERULEEFFECT] = original_rule_effect
    restored = true
  end

  visual_capture_armed = false
  visual_capture_rule_update_seen = false
  visual_capture_original_rule_effect = 0
  visual_capture_world = ""
  visual_capture_level = ""
  visual_capture_removed_bloom_count = 0
  visual_capture_hook_error = nil
  return restored,original_rule_effect
end

local function emit_error(code,message,request,details)
  emit("error", {
    code = code,
    message = tostring(message),
    details = details or {},
  }, request)
end

local function reject_during_visual_capture(request,operation)
  if not visual_capture_armed then
    return false
  end
  emit_error(
    "visual_capture_active",
    "finish the armed visual capture before " .. operation,
    request
  )
  return true
end

local function bridge_busy()
  return pending_step ~= nil
    or pending_load ~= nil
    or pending_reset ~= nil
    or pending_select ~= nil
    or pending_visual_capture ~= nil
end

local function valid_component(value)
  return type(value) == "string"
    and string.len(value) > 0
    and string.match(value, "^[%w_%-]+$") ~= nil
end

local INTRO_NEUTRALIZATION_POLICY =
  "first-launch-intro-neutralization/1"

local function intro_state_indices()
  local raw = {
    intro_phase = INTROPHASE,
    intro_timer = INTROTIMER,
    very_first_time = VERYFIRSTTIME,
    ending_phase = ENDPHASE,
    all_is_done_phase = ALLISDONE,
  }
  local result = {}

  for name,value in pairs(raw) do
    if type(value) ~= "number"
        or value < 1
        or value ~= math.floor(value) then
      return nil,"native intro state index is unavailable: " .. name
    end
    result[name] = value
  end

  if result.intro_phase == result.intro_timer
      or result.intro_phase == result.very_first_time
      or result.intro_timer == result.very_first_time then
    return nil,"native intro state indices unexpectedly overlap"
  end
  return result,nil
end

local function find_data_ending_object()
  if mmf == nil or type(mmf.newObject) ~= "function" then
    return nil,"mmf.newObject is unavailable"
  end
  if observed_introdata_id == nil then
    return nil,"native dointro callback was not observed before direct LOAD"
  end

  -- dointro(introdataid) is the native callback's authoritative handle. The
  -- Version-481d system list does not expose Data_ending, so validate the
  -- observed object directly instead of guessing a fixed ID from a list.
  local object_ok,object = pcall(mmf.newObject, observed_introdata_id)
  if not object_ok or object == nil then
    return nil,"could not open the Data_ending object observed by dointro"
  end
  local class_ok,class_name = pcall(function()
    return tostring(object.className or "")
  end)
  if not class_ok or class_name ~= "Data_ending" then
    return nil,"dointro callback object is not Data_ending: "
      .. tostring(class_name)
  end

  -- Use MF_getlist_system only as an optional cross-check. Some builds return
  -- zero Data_ending entries; any entry they do return must be this same
  -- callback object. Deduplicate because the API may repeat system objects.
  local system_match_count = nil
  if type(MF_getlist_system) == "function" then
    local list_ok,system_objects = pcall(MF_getlist_system)
    if list_ok and type(system_objects) == "table" then
      system_match_count = 0
      local seen = {}
      for _,fixed in ipairs(system_objects) do
        local key = tostring(fixed)
        if not seen[key] then
          seen[key] = true
          local listed_ok,listed = pcall(mmf.newObject, fixed)
          if listed_ok and listed ~= nil then
            local listed_class_ok,listed_class = pcall(function()
              return tostring(listed.className or "")
            end)
            if listed_class_ok and listed_class == "Data_ending" then
              system_match_count = system_match_count + 1
              if key ~= tostring(observed_introdata_id) then
                return nil,"system list exposed a different Data_ending object"
              end
            end
          end
        end
      end
      if system_match_count > 1 then
        return nil,"system list exposed multiple Data_ending objects"
      end
    end
  end

  return {
    fixed = observed_introdata_id,
    object = object,
    system_match_count = system_match_count,
  },nil
end

local function read_intro_state(fixed,indices)
  local read_ok,state = pcall(function()
    local object = mmf.newObject(fixed)
    if object == nil or tostring(object.className or "") ~= "Data_ending" then
      error("the native Data_ending object is no longer available")
    end
    if object.values == nil then
      error("the native Data_ending values array is unavailable")
    end

    local function value_at(index,name)
      local value = tonumber(object.values[index])
      if value == nil then
        error("native Data_ending value is not numeric: " .. name)
      end
      return value
    end

    return {
      object = object,
      intro_phase = value_at(indices.intro_phase,"INTROPHASE"),
      intro_timer = value_at(indices.intro_timer,"INTROTIMER"),
      very_first_time = value_at(
        indices.very_first_time,
        "VERYFIRSTTIME"
      ),
      ending_phase = value_at(indices.ending_phase,"ENDPHASE"),
      all_is_done_phase = value_at(
        indices.all_is_done_phase,
        "ALLISDONE"
      ),
    }
  end)
  if not read_ok then
    return nil,tostring(state)
  end
  return state,nil
end

local function neutralize_first_launch_intro()
  if type(retail_dointro) ~= "function"
      or dointro ~= benchmark_dointro then
    return nil,"native dointro handler is not guarded by the benchmark bridge"
  end

  local indices,index_error = intro_state_indices()
  if indices == nil then
    return nil,index_error
  end
  local candidate,find_error = find_data_ending_object()
  if candidate == nil then
    return nil,find_error
  end
  local before,read_error = read_intro_state(candidate.fixed,indices)
  if before == nil then
    return nil,read_error
  end
  if before.ending_phase ~= 0 or before.all_is_done_phase ~= 0 then
    return nil,"refusing to neutralize intro during an active native ending"
  end

  local write_ok,write_error = pcall(function()
    before.object.values[indices.intro_phase] = 0
    before.object.values[indices.intro_timer] = 0
    before.object.values[indices.very_first_time] = 0
  end)
  if not write_ok then
    return nil,"could not write native intro state: " .. tostring(write_error)
  end

  local after,verify_error = read_intro_state(candidate.fixed,indices)
  if after == nil then
    return nil,verify_error
  end
  if after.intro_phase ~= 0
      or after.intro_timer ~= 0
      or after.very_first_time ~= 0 then
    return nil,"native intro state did not remain neutral after assignment"
  end

  guarded_introdata_id = candidate.fixed
  intro_guard_error = nil
  intro_guard_active = true
  return {
    policy = INTRO_NEUTRALIZATION_POLICY,
    object_class = "Data_ending",
    object_fixed = tostring(candidate.fixed),
    callback_observed = observed_introdata_id ~= nil,
    system_list_match_count = candidate.system_match_count,
    previous_intro_phase = before.intro_phase,
    previous_intro_timer = before.intro_timer,
    previous_very_first_time = before.very_first_time,
    intro_phase = after.intro_phase,
    intro_timer = after.intro_timer,
    very_first_time = after.very_first_time,
  },nil
end

local function verify_intro_guard()
  if not intro_guard_active then
    return false,"a direct LOAD has not neutralized the retail intro"
  end
  if dointro ~= benchmark_dointro then
    return false,"the guarded native dointro handler was replaced"
  end
  if intro_guard_error ~= nil then
    return false,intro_guard_error
  end

  local indices,index_error = intro_state_indices()
  if indices == nil then
    return false,index_error
  end
  local state,state_error = read_intro_state(guarded_introdata_id,indices)
  if state == nil then
    return false,state_error
  end
  if state.intro_phase ~= 0
      or state.intro_timer ~= 0
      or state.very_first_time ~= 0 then
    return false,"native intro state changed after direct LOAD"
  end
  return true,nil
end

local function require_intro_guard(request,operation)
  local ok,guard_error = verify_intro_guard()
  if ok then
    return true
  end
  emit_error(
    "intro_neutralization_required",
    "cannot " .. operation .. ": " .. tostring(guard_error),
    request,
    {policy = INTRO_NEUTRALIZATION_POLICY}
  )
  return false
end

local function sync_level_to_convert()
  if type(level_to_convert) == "table" then
    last_seen_level_to_convert = level_to_convert
  else
    last_seen_level_to_convert = nil
  end
end

local function capture_level_conversion()
  if type(level_to_convert) == "table"
      and level_to_convert ~= last_seen_level_to_convert
      and type(level_to_convert[2]) == "table"
      and #level_to_convert[2] > 0 then
    local objects = {}
    for _,mat in ipairs(level_to_convert[2]) do
      table.insert(objects, tostring(mat))
    end
    last_seen_level_to_convert = level_to_convert
    return {
      level = tostring(level_to_convert[1] or ""),
      objects = objects,
    }
  end
  return nil
end

local function handle_load(request)
  local world = request.world
  local level = request.level
  local capture_requested = tonumber(request.visual_capture) == 1

  if bridge_busy() then
    emit_error("busy", "another state-changing request is pending", request)
    return
  end
  if reject_during_visual_capture(request,"loading another level") then
    return
  end

  if not valid_component(world) or not valid_component(level) then
    emit_error(
      "invalid_level",
      "world and level may contain only letters, digits, underscore, or dash",
      request
    )
    return
  end

  local level_map = "Data/Worlds/" .. world .. "/" .. level .. ".l"
  local level_metadata = "Data/Worlds/" .. world .. "/" .. level .. ".ld"
  local world_metadata = "Data/Worlds/" .. world .. "/world_data.txt"

  if not MF_findfile(world_metadata)
      or not MF_findfile(level_map)
      or not MF_findfile(level_metadata) then
    emit_error("level_not_found", "native level files were not found", request, {
      world_file = world_metadata,
      map_file = level_map,
      metadata_file = level_metadata,
    })
    return
  end

  -- The target transition is forbidden until the inherited retail intro is
  -- both synchronously cleared and independently read back as neutral.  This
  -- happens before pending_load, changelevel(), or any target simulation.
  local intro_neutralization,intro_error = neutralize_first_launch_intro()
  if intro_neutralization == nil then
    emit_error(
      "intro_neutralization_failed",
      intro_error,
      request,
      {policy = INTRO_NEUTRALIZATION_POLICY}
    )
    return
  end

  clear_completed_step()
  pending_load = request
  won = false
  turn = 0

  local ok,load_error = pcall(function()
    MF_setfile("world", world_metadata)
    generaldata.strings[WORLD] = world

    if string.len(tostring(generaldata.strings[BASEWORLD] or "")) == 0 then
      generaldata.strings[BASEWORLD] = "baba"
    end

    -- At a fresh process's title screen the native object reference table has
    -- not necessarily been populated yet.  worldinit() is the game's own
    -- initialization routine and is safe to skip once references exist.
    if type(unitreference) == "table" and next(unitreference) == nil then
      worldinit()
    end

    MF_setfile("level", level_metadata)
    if capture_requested then
      visual_capture_armed = true
      visual_capture_rule_update_seen = false
      visual_capture_original_rule_effect =
        tonumber(MF_read("level", "general", "disableruleeffect")) or 0
      visual_capture_world = world
      visual_capture_level = level
      visual_capture_removed_bloom_count = 0
      visual_capture_hook_error = nil
    end
    sync_level_to_convert()
    changelevel(
      level,
      tonumber(request.number) or 0,
      tonumber(request.level_type) or 0,
      true
    )

    generaldata.values[TRANSITIONREASON] = 9
    generaldata.values[IGNORE] = 1
    generaldata.values[WINTIMER] = 0
    generaldata3.values[STOPTRANSITION] = 1
    generaldata.values[TRANSITIONED] = 0
    MF_loop("transition", 1)
  end)

  if not ok then
    pending_load = nil
    if visual_capture_armed then
      disarm_visual_capture()
    end
    emit_error("native_load_failed", load_error, request)
    return
  end

  emit("load_accepted", {
    intro_neutralization = intro_neutralization,
    target = {
      world = world,
      level = level,
      number = tonumber(request.number) or 0,
      level_type = tonumber(request.level_type) or 0,
      visual_capture = capture_requested,
    },
  }, request)
end

local action_to_native_key = {
  U = "up",
  D = "down",
  L = "left",
  R = "right",
  WAIT = "idle",
}

local function handle_step(request)
  if bridge_busy() then
    emit_error("busy", "another state-changing request is pending", request)
    return
  end
  if reject_during_visual_capture(request,"sending a puzzle action") then
    return
  end

  if not is_in_level() then
    emit_error("not_in_level", "a movement command requires an active level", request)
    return
  end
  if not require_intro_guard(request,"execute a puzzle action") then
    return
  end

  local action = string.upper(tostring(request.action or request.command or ""))
  if action == "STEP" then
    action = string.upper(tostring(request.action or ""))
  end
  local native_key = action_to_native_key[action]
  if native_key == nil then
    emit_error("invalid_action", "expected U, D, L, R, or WAIT", request, {
      action = action,
    })
    return
  end

  request.action = action
  clear_completed_step()
  pending_step = request

  local ok,command_error = pcall(command, native_key, 1)
  if not ok then
    pending_step = nil
    emit_error("native_command_failed", command_error, request, {
      action = action,
      native_key = native_key,
    })
  end
end

local function selected_map_targets()
  local targets = {}
  local seen = {}

  if type(getunitswitheffect) ~= "function"
      or type(findallhere) ~= "function" then
    return targets
  end

  local cursors = getunitswitheffect("select", true)

  for _,cursor in ipairs(cursors) do
    local targetfound = MF_findunit_fixed(cursor.values[CURSOR_ONLEVEL])

    if targetfound then
      local here = findallhere(
        cursor.values[XPOS],
        cursor.values[YPOS],
        cursor.fixed
      )

      for _,unitid in ipairs(here) do
        local level = mmf.newObject(unitid)
        local valid = string.len(tostring(level.strings[U_LEVELFILE] or "")) > 0
          and string.len(tostring(level.strings[U_LEVELNAME] or "")) > 0
          and (tonumber(generaldata.values[IGNORE]) or 0) == 0
          and (tonumber(level.values[COMPLETED]) or 0) > 1

        if valid then
          for _,other_cursor in ipairs(cursors) do
            if other_cursor.fixed == unitid then
              valid = false
              break
            end
          end
        end

        if valid and not seen[unitid] then
          seen[unitid] = true
          table.insert(targets, {
            fixed = tostring(unitid),
            world = current_world(),
            level = tostring(level.strings[U_LEVELFILE] or ""),
            name = tostring(level.strings[U_LEVELNAME] or ""),
            x = tonumber(level.values[XPOS]) or 0,
            y = tonumber(level.values[YPOS]) or 0,
          })
        end
      end
    end
  end

  return targets
end

local function handle_select(request)
  if bridge_busy() then
    emit_error("busy", "another state-changing request is pending", request)
    return
  end
  if reject_during_visual_capture(request,"selecting a map level") then
    return
  end

  if not is_in_level() then
    emit_error("not_in_level", "select requires an active level", request)
    return
  end
  if not require_intro_guard(request,"select a map level") then
    return
  end

  if type(mapcursor_enter) ~= "function"
      or vardata == nil
      or vardata.fixed == nil then
    emit_error(
      "select_unavailable",
      "the native map-confirm function is unavailable",
      request
    )
    return
  end

  local targets = selected_map_targets()
  if #targets == 0 then
    emit_error(
      "nothing_to_select",
      "no unlocked native level is selected by CURSOR IS SELECT",
      request
    )
    return
  elseif #targets > 1 then
    emit_error(
      "ambiguous_selection",
      "multiple native levels are selected; menu selection is unsupported",
      request,
      {targets = targets}
    )
    return
  end

  clear_completed_step()
  pending_select = request
  local ok,select_error = pcall(mapcursor_enter, vardata.fixed)
  if not ok then
    pending_select = nil
    emit_error("native_select_failed", select_error, request, {
      target = targets[1],
    })
    return
  end

  emit("select_accepted", {
    action = "SELECT",
    target = targets[1],
  }, request)
end

local function handle_reset(request)
  if bridge_busy() then
    emit_error("busy", "another state-changing request is pending", request)
    return
  end
  if reject_during_visual_capture(request,"resetting the level") then
    return
  end

  if not is_in_level() then
    emit_error("not_in_level", "reset requires an active level", request)
    return
  end
  if not require_intro_guard(request,"reset the benchmark level") then
    return
  end

  clear_completed_step()
  pending_reset = request
  won = false
  turn = 0

  local ok,restart_error = pcall(MF_restart, true)
  if not ok then
    pending_reset = nil
    emit_error("native_reset_failed", restart_error, request)
  end
end

local function handle_prepare_visual_capture(request)
  if bridge_busy() then
    emit_error("busy", "another state-changing request is pending", request)
    return
  end

  if not is_in_level() then
    emit_error(
      "not_in_level",
      "visual-capture preparation requires an active level",
      request
    )
    return
  end
  if not visual_capture_armed
      or not visual_capture_rule_update_seen
      or visual_capture_hook_error ~= nil
      or current_world() ~= visual_capture_world
      or current_level() ~= visual_capture_level then
    emit_error(
      "visual_capture_not_armed",
      "the current level was not loaded with pre-rule visual suppression",
      request,
      {
        armed = visual_capture_armed,
        rule_update_seen = visual_capture_rule_update_seen,
        hook_error = visual_capture_hook_error,
        expected_world = visual_capture_world,
        expected_level = visual_capture_level,
      }
    )
    return
  end

  clear_completed_step()
  local ok,cleanup_error,bloom_removed = clear_visual_capture_artifacts()
  if not ok then
    emit_error(
      "visual_capture_cleanup_failed",
      cleanup_error,
      request
    )
    return
  end

  visual_capture_removed_bloom_count =
    visual_capture_removed_bloom_count + (bloom_removed or 0)
  pending_visual_capture = request
  visual_capture_stable_frames = 0
end

local function handle_finish_visual_capture(request)
  if bridge_busy() then
    emit_error("busy", "another state-changing request is pending", request)
    return
  end
  if not visual_capture_armed then
    emit_error(
      "visual_capture_not_armed",
      "there is no armed visual capture to finish",
      request
    )
    return
  end
  if not is_in_level() or not level_is_stable() then
    emit_error(
      "visual_capture_finish_unstable",
      "visual capture can be finished only in its stable source level",
      request
    )
    return
  end

  local removed = visual_capture_removed_bloom_count
  local continuous_cleanup_error = visual_capture_hook_error
  local source_world = visual_capture_world
  local source_level = visual_capture_level
  local restored,original_rule_effect = disarm_visual_capture()
  if not restored then
    emit_error(
      "visual_capture_restore_failed",
      "could not restore the authored native rule-effect flag",
      request
    )
    return
  end
  if continuous_cleanup_error ~= nil then
    emit_error(
      "visual_capture_cleanup_failed",
      continuous_cleanup_error,
      request,
      {capture_settings_restored = true}
    )
    return
  end

  emit("visual_capture_finished", {
    source_world = source_world,
    source_level = source_level,
    rule_effects_restored = true,
    authored_rule_effect_flag = original_rule_effect,
    removed_rule_bloom_objects = removed,
    state = snapshot(),
  }, request)
end

local function dispatch(request)
  local command_name = string.upper(tostring(request.command or ""))

  if command_name == "PING" then
    emit("pong", {
      in_level = is_in_level(),
      menu = current_menu(),
    }, request)
  elseif command_name == "OBSERVE" then
    emit("observation", {
      state = snapshot(),
    }, request)
  elseif command_name == "LOAD" then
    handle_load(request)
  elseif command_name == "RESET" then
    handle_reset(request)
  elseif command_name == "SELECT" then
    handle_select(request)
  elseif command_name == "PREPARE_VISUAL_CAPTURE" then
    handle_prepare_visual_capture(request)
  elseif command_name == "FINISH_VISUAL_CAPTURE" then
    handle_finish_visual_capture(request)
  elseif command_name == "STEP"
      or action_to_native_key[command_name] ~= nil then
    if command_name ~= "STEP" then
      request.action = command_name
    end
    handle_step(request)
  else
    emit_error("unknown_command", "unsupported bridge command", request, {
      command = tostring(request.command or ""),
    })
  end
end

local function read_request(expected_sequence)
  local command_path = config.command_file_prefix
    .. string.format("%09d", expected_sequence)
    .. ".ini"

  if not MF_findfile(command_path) then
    return nil
  end

  local request = {}
  local ok,result = with_level_storage(command_path, function()
    request.session = MF_read("level", "request", "session")
    request.seq = tonumber(MF_read("level", "request", "seq")) or 0
    request.id = MF_read("level", "request", "id")
    request.command = MF_read("level", "request", "command")
    request.action = MF_read("level", "request", "action")
    request.world = MF_read("level", "request", "world")
    request.level = MF_read("level", "request", "level")
    request.number = tonumber(MF_read("level", "request", "number")) or 0
    request.level_type =
      tonumber(MF_read("level", "request", "level_type")) or 0
    request.visual_capture =
      tonumber(MF_read("level", "request", "visual_capture")) or 0
  end)

  if not ok then
    print("BIY_BENCH failed to read request: " .. tostring(result))
    return nil
  end

  return request
end

local function poll_request()
  if polling then
    return
  end

  polling = true
  local expected_sequence = last_request_sequence + 1
  local request = read_request(expected_sequence)

  if request ~= nil then
    last_request_sequence = expected_sequence

    if request.seq ~= expected_sequence then
      emit_error(
        "sequence_mismatch",
        "request.seq does not match its command filename",
        request,
        {
          expected = expected_sequence,
          received = request.seq,
        }
      )
    elseif tostring(request.session or "") ~= config.session_id then
      emit_error("session_mismatch", "request session does not match bridge", request, {
        expected = config.session_id,
        received = tostring(request.session or ""),
      })
    elseif string.len(tostring(request.id or "")) == 0 then
      emit_error("missing_request_id", "request.id must be nonempty", request)
    else
      dispatch(request)
    end
  end

  polling = false
end

-- The native rule-update hook runs before postrules() creates the delayed
-- MF_particles_for_unit("bling", ...) burst for newly active rule words.
-- Arm this before changelevel(); a post-load cleanup would be too late for
-- the initial one-shot rule effect.
table.insert(mod_hook_functions["rule_update"], function(_)
  if visual_capture_armed
      and generaldata5 ~= nil
      and generaldata5.values ~= nil
      and LEVEL_DISABLERULEEFFECT ~= nil then
    generaldata5.values[LEVEL_DISABLERULEEFFECT] = 1
    visual_capture_rule_update_seen = true
  end
end)

table.insert(mod_hook_functions["level_start"], function(_)
  clear_completed_step()
  turn = 0
  won = false
  level_ready_request = pending_load or pending_reset or pending_select
  awaiting_level_ready = true
  level_ready_stable_frames = 0

  sync_level_to_convert()
  emit("level_start", {
    provisional = true,
    state = snapshot(),
  }, level_ready_request)
end)

table.insert(mod_hook_functions["level_end"], function(_)
  clear_completed_step()
  emit("level_end", {
    state = snapshot(),
  }, pending_load or pending_select)
end)

table.insert(mod_hook_functions["level_restart"], function(_)
  clear_completed_step()
  turn = 0
  won = false
  emit("level_restart", {
    state = snapshot(),
  }, pending_reset)
end)

table.insert(mod_hook_functions["command_given"], function(extra)
  emit("command_given", {
    native_command = tostring(extra[1] or ""),
    player = tonumber(extra[2]) or 1,
    action = pending_step and pending_step.action or nil,
  }, pending_step)
end)

-- Version 481d invokes turn_end with an empty extra table: the documented
-- player_found argument is never supplied (every historical trace reported
-- 0 even with BABA IS YOU active).  Read the engine's own NOPLAYER flag,
-- which findplayer() maintains, and honour the argument if a build sends it.
local function player_found_flag(extra)
  local value = nil
  if type(extra) == "table" then
    value = extra[1]
  end
  if value == true or value == 1 then
    return 1
  end
  if value == false or value == 0 then
    return 0
  end
  if generaldata2 ~= nil
      and generaldata2.values ~= nil
      and NOPLAYER ~= nil then
    local noplayer = tonumber(generaldata2.values[NOPLAYER])
    if noplayer ~= nil then
      if noplayer == 0 then
        return 1
      end
      return 0
    end
  end
  return 0
end

table.insert(mod_hook_functions["turn_end"], function(extra)
  turn = turn + 1
  local request = pending_step

  emit("turn", {
    action = request and request.action or nil,
    player_found = player_found_flag(extra),
    -- Directly loaded levels can leave the playfield before the next
    -- heartbeat. Capture the transition on that turn, outside the state hash.
    exit_status = current_level() == "" and heartbeat_payload().native_status or nil,
    level_conversion = capture_level_conversion(),
    state = snapshot(),
  }, request)

  -- Version 481d may invoke level_win immediately after turn_end. Preserve
  -- only enough context to correlate that same-frame, same-level callback;
  -- every state-changing or level-lifecycle boundary clears the fallback.
  remember_completed_step(request)
  pending_step = nil
  -- Two unpaced Version-481d replays crashed at the same native instruction
  -- after different action prefixes. A 46-frame post-turn safety interval
  -- eliminated the fault in the diagnostic and canonical replays. Keep
  -- puzzle actions unchanged while applying that empirically validated
  -- interval; the commercial engine's precise internal mechanism is unknown.
  -- 46 is only the default without a config file: the evaluator of the
  -- published results sets 6 (REPLAY_SETTLE_FRAMES_AFTER_STEP in config.py).
  next_request_frame = frame + config.settle_frames_after_step
end)

table.insert(mod_hook_functions["level_win"], function(_)
  local request = step_request_for_win()
  won = true
  emit("level_win", {
    native = true,
    state = snapshot(),
  }, request)
end)

table.insert(mod_hook_functions["always"], function(_)
  frame = frame + 1

  if not initialized then
    initialized = true
    emit("ready", {
      state_schema = STATE_SCHEMA,
      command_file_prefix = config.command_file_prefix,
      event_file_prefix = config.event_file_prefix,
      heartbeat_file = config.heartbeat_file,
      io_library_available = io ~= nil,
      native_actions = {"U", "D", "L", "R", "WAIT", "SELECT"},
      direct_load_intro_neutralization = INTRO_NEUTRALIZATION_POLICY,
    }, nil)
    write_heartbeat()
  end

  if frame % config.poll_every_frames == 0
      and frame >= next_request_frame then
    poll_request()
  end

  if awaiting_level_ready and level_ready_request ~= nil then
    local guard_ok,guard_error = verify_intro_guard()
    if not guard_ok then
      local failed_request = level_ready_request
      if visual_capture_armed then
        disarm_visual_capture()
      end
      clear_completed_step()
      awaiting_level_ready = false
      level_ready_request = nil
      level_ready_stable_frames = 0
      pending_load = nil
      pending_reset = nil
      pending_step = nil
      pending_select = nil
      emit_error(
        "intro_neutralization_lost",
        guard_error,
        failed_request,
        {policy = INTRO_NEUTRALIZATION_POLICY}
      )
    end
  end

  if awaiting_level_ready then
    if level_is_stable() then
      level_ready_stable_frames = level_ready_stable_frames + 1
    else
      level_ready_stable_frames = 0
    end

    if level_ready_stable_frames >= 2 then
      clear_completed_step()
      sync_level_to_convert()
      emit("level_ready", {
        state = snapshot(),
      }, level_ready_request)

      awaiting_level_ready = false
      level_ready_request = nil
      level_ready_stable_frames = 0
      pending_load = nil
      pending_reset = nil
      pending_step = nil
      pending_select = nil
    end
  end

  if pending_visual_capture ~= nil then
    local cleaned = false
    local cleanup_error = nil
    if level_is_stable() then
      -- Reassert cleanup on both confirmation frames. This catches a native
      -- redraw that recreates a current-level control special after the
      -- request was first accepted.
      local cleanup_ok,error_message,bloom_removed =
        clear_visual_capture_artifacts()
      cleaned = cleanup_ok
      cleanup_error = error_message
      visual_capture_removed_bloom_count =
        visual_capture_removed_bloom_count + (bloom_removed or 0)
    end

    if cleaned then
      visual_capture_stable_frames = visual_capture_stable_frames + 1
    elseif cleanup_error ~= nil then
      local request = pending_visual_capture
      pending_visual_capture = nil
      visual_capture_stable_frames = 0
      emit_error(
        "visual_capture_cleanup_failed",
        cleanup_error,
        request
      )
    else
      visual_capture_stable_frames = 0
    end

    if visual_capture_stable_frames >= 2 then
      local request = pending_visual_capture
      emit("visual_capture_ready", {
        control_icon_count = 0,
        cleared_letter_group = "InGame",
        rule_effects_disabled = true,
        rule_update_suppressed = visual_capture_rule_update_seen,
        idle_animation_frozen = true,
        idle_timer = tonumber(generaldata3.values[IDLETIME]) or -1,
        rule_bloom_object_count = 0,
        removed_rule_bloom_objects = visual_capture_removed_bloom_count,
        stable_frames = visual_capture_stable_frames,
        state = snapshot(),
      }, request)
      pending_visual_capture = nil
      visual_capture_stable_frames = 0
    end
  end

  -- Keep the framebuffer clean until FINISH_VISUAL_CAPTURE. Version 481d
  -- recreates the staggered Flower_* rule animation long after level_ready;
  -- a one-shot purge or fixed sleep therefore has an unavoidable race.
  if visual_capture_armed
      and pending_visual_capture == nil
      and level_is_stable() then
    local cleanup_ok,cleanup_error,bloom_removed =
      clear_visual_capture_artifacts()
    if cleanup_ok then
      visual_capture_removed_bloom_count =
        visual_capture_removed_bloom_count + (bloom_removed or 0)
    else
      visual_capture_hook_error = cleanup_error
    end
  end

  -- Prevent direct-loaded won levels from exiting into an empty map after
  -- WINTIMER reaches 130 frames (~2.17s) while a worker sits idle.
  if won
      and (type(leveltree) ~= "table" or #leveltree <= 1)
      and generaldata ~= nil
      and generaldata.values ~= nil
      and WINTIMER ~= nil then
    local wt = tonumber(generaldata.values[WINTIMER]) or 0
    if wt >= 100 then
      generaldata.values[WINTIMER] = 100
    end
  end

  if frame % config.heartbeat_every_frames == 0 then
    write_heartbeat()
  end
end)

print(
  "BIY_BENCH loaded protocol="
    .. BRIDGE_PROTOCOL
    .. " version="
    .. tostring(MF_getversion())
    .. " session="
    .. config.session_id
)
