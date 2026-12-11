import pandas as pd
import requests
import json
import datetime
from dateutil.parser import parse
import numpy as np
import time



# def get_config(file="local.ini", sec="DEFAULT"):
#   """Reads a section of a configpareser INI file"""
#   import configparser
#   config = configparser.ConfigParser()
#   config.read(file)
#   section = config[sec]
#   out = {}
#   for i in section.items():
#     out[i[0]] = i[1]
#   return out


def unix_time_millis(dt):
  return (dt - epoch).total_seconds() * 1000

epoch = datetime.datetime(1970, 1, 1)

# ThingsBoard guarda los ts en UTC; get_df los regresa en hora local de la
# Ciudad de México (UTC-6 todo el año desde que se eliminó el horario de verano).
UTC_OFFSET = pd.Timedelta('-6h')


def _local_to_ms(dt):
    """
    Converts the datetime given to get_df into the epoch milliseconds that
    ThingsBoard expects. A naive datetime is local time (UTC-6), the same
    clock as the index get_df returns; a tz-aware one keeps its own zone.
    """
    ts = pd.Timestamp(dt)
    if ts.tzinfo is None:
        ts = (ts - UTC_OFFSET).tz_localize('UTC')
    return int(ts.timestamp() * 1000)


def _telemetry_to_df(text, key):
    """
    Parses the body of a ThingsBoard timeseries response,
    {"<key>": [{"ts": <ms>, "value": "<str>"}, ...]},
    into the DataFrame returned by TB.get_df: index ts shifted -6 h and a
    single float64 column named key.

    The body is decoded with json.loads so key is only ever used as a plain
    string. pd.read_json tries to parse the top-level names as dates, which
    turned sensor names such as "T36" into Timestamp('2036-01-01').

    The server sends the newest record first; the result is sorted by ts.
    A key without records in the range gives an empty column.
    """
    records = json.loads(text).get(key, [])
    if not records:
        return pd.DataFrame({key: pd.Series(dtype="float64")},
                            index=pd.DatetimeIndex([], name="ts"))
    df = pd.DataFrame(records)
    df.ts = pd.to_datetime(df.ts,unit='ms')
    df = df.set_index('ts')
    df.columns = [key]
    df[key] = pd.to_numeric(df[key], errors="coerce").astype("float64")
    df = df.dropna()
    df.index += UTC_OFFSET
    return df.sort_index()


class TB:
    """
    Reads device data 
    TB(config_file='local.ini',device_name='DEFAULT')
    config_file: Initialization file which cointains sections, each section is a device
                 in ThingsBoard, so each one has a token, device_id, tenant, password, host and port.
                 By default, TB class looks for local.ini and section to DEFAULT
    section: By default DEFAULT is used and is used to specify the device

    """
    def __init__(self,config_file='local.ini',device_name='DEFAULT'):
        """
        
        """
        import pandas as pd
        import requests
        import json
        from dateutil.parser import parse
        import configparser
        config = configparser.ConfigParser()
        config.read(config_file)
        section = config[device_name]
        out = {}
        for i in section.items():
            out[i[0]] = i[1]
        self.init = out
        auth_url = "http://{}:{}/api/auth/login".format(self.init["host"], self.init["port"])
        data = {"username": self.init["tenant"], "password": self.init["password"]}
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json'}
        r = requests.post(auth_url, data=json.dumps(data), headers=headers)
        self.jwt_token = json.loads(r.text)['token']
        timeseries = "http://{}:{}/api/plugins/telemetry/DEVICE/{}/keys/timeseries".format(self.init["host"], self.init["port"], self.init["device_id"])
        headers = {"Content-Type":"application/json", "X-Authorization": "Bearer {}".format(self.jwt_token)}
        key = requests.get(timeseries, headers=headers)
        self.key = list(key.text)
        print(key.text)

#         return self.key

    def unix_time_millis(dt):
      return (dt - epoch).total_seconds() * 1000
    
    def request(self):
        auth_url = "http://{}:{}/api/auth/login".format(self.init["host"], self.init["port"])
        data = {"username": self.init["tenant"], "password": self.init["password"]}
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json'}
        r = requests.post(auth_url, data=json.dumps(data), headers=headers)
        self.jwt_token = json.loads(r.text)['token']
        timeseries = "http://{}:{}/api/plugins/telemetry/DEVICE/{}/keys/timeseries".format(self.init["host"], self.init["port"], self.init["device_id"])
        headers = {"Content-Type":"application/json", "X-Authorization": "Bearer {}".format(self.jwt_token)}
        keys = requests.get(timeseries, headers=headers)
        self.keys = list(keys.text)
        print(keys.text)
    def get_df(self,key="NONE",
               start_datetime=parse('2015-01-01'),
               end_datetime=None,
               Lat=0):
        """
        Downloads the telemetry of key between start_datetime and end_datetime.

        key: a sensor name, or a list of them; a list gives one column per
             sensor, joined on the union of their timestamps, sorted.
        start_datetime, end_datetime: datetimes or strings. Naive values are
             local time (UTC-6), the same clock as the returned index.
             end_datetime defaults to the moment of the call.
        """
        if type(start_datetime) == str:
            start_datetime = parse(start_datetime)

        if type(end_datetime) == str:
            end_datetime = parse(end_datetime)
        auth_url = "http://{}:{}/api/auth/login".format(self.init["host"], self.init["port"])
        data = {"username": self.init["tenant"], "password": self.init["password"]}
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json'}
        r = requests.post(auth_url, data=json.dumps(data), headers=headers)
        self.jwt_token = json.loads(r.text)['token']
        headers = {"Content-Type":"application/json", "X-Authorization": "Bearer {}".format(self.jwt_token)}

        keys = [key] if isinstance(key, str) else list(key)
        self.key = key
        start_m = _local_to_ms(start_datetime)
        if end_datetime is None:
            end_m = int(time.time() * 1000)
        else:
            end_m = _local_to_ms(end_datetime)
        interval= 20000
        limit   = 10000000
        agg     = "NONE"
        timeseries = "http://{}:{}/api/plugins/telemetry/DEVICE/{}/values/timeseries?keys={}&startTs={}&endTs={}&interval={}&limit={}&agg={}".format(self.init["host"],
                                                                                                                                                     self.init["port"],
                                                                                                                                                     self.init["device_id"],
                                                                                                                                                     ",".join(keys),
                                                                                                                                                     start_m,
                                                                                                                                                     end_m,
                                                                                                                                                     interval,
                                                                                                                                                     limit,
                                                                                                                                                     agg)

#         print(timeseries)
        telemetry = requests.get(timeseries, headers=headers)
#         time.sleep(10)
        frames = [_telemetry_to_df(telemetry.text, k) for k in keys]
        if len(frames) == 1:
            df = frames[0]
        else:
            df = pd.concat(frames, axis=1, sort=True)
        self.datos = df
        return df
