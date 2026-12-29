//! The harakat, in a thread of their own, so that no recognised word ever waits for them.

use crate::files::{CHARACTERS, Files, HARAKAT, damaged};
use crate::messages::{Problem, Reply, call_of, failed, guarded, text_of};
use khatt_harakat::Network;
use serde_json::{Value, json};
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread::{Builder, JoinHandle};

const LONGEST: usize = 2000; // characters in one text; the page sends at most 600 and one word

pub struct Thread {
    orders: Sender<Value>,
    handle: JoinHandle<()>,
}

impl Thread {
    pub fn start(files: Files, reply: Reply) -> Thread {
        let (sender, orders) = channel();
        let handle = Builder::new().name("khatt-harakat".into()).spawn(move || work(files, reply, orders)).expect("a thread");
        Thread { orders: sender, handle }
    }

    /// Waits until everything is answered.
    pub fn finish(self) {
        drop(self.orders);
        let _ = self.handle.join(); // it has reported its own mistakes
    }

    pub fn take(&self, message: &Value) -> Result<(), Problem> {
        self.orders.send(message.clone()).map_err(|_| Problem::new("harakat_failed", "the thread has ended"))
    }
}

fn work(files: Files, reply: Reply, orders: Receiver<Value>) {
    let mut network = None;
    for order in orders {
        match guarded(|| answer(&files, &mut network, &order)) {
            Ok(result) => reply.done(call_of(&order), result),
            Err(problem) => reply.send(failed(call_of(&order), &problem)),
        }
    }
}

fn answer(files: &Files, network: &mut Option<Network>, order: &Value) -> Result<Value, Problem> {
    if text_of(order, "type")? == "load-harakat" {
        if network.is_none() {
            let weights = files.read_numbers(HARAKAT)?;
            *network = Some(Network::new(&weights).ok_or_else(|| damaged(HARAKAT, "does not fit this program"))?);
        }
        let numbers = serde_json::from_str::<Value>(&files.read_text(CHARACTERS)?);
        return numbers.map_err(|error| damaged(CHARACTERS, error));
    }
    let network = network.as_ref().ok_or_else(|| Problem::bad("the harakat are not loaded"))?;
    let texts = order.get("texts").and_then(Value::as_array).ok_or_else(|| Problem::bad("no texts"))?;
    let texts: Vec<Vec<u8>> = texts.iter().map(numbers_of).collect::<Result<_, _>>()?;
    Ok(json!(texts.iter().map(|text| network.marks(text)).collect::<Vec<_>>()))
}

/// The numbers of a text's characters.
fn numbers_of(text: &Value) -> Result<Vec<u8>, Problem> {
    let list = text.as_array().filter(|list| !list.is_empty() && list.len() <= LONGEST);
    let known = |number: &Value| number.as_u64().filter(|&n| n < khatt_harakat::CHARACTERS as u64).map(|n| n as u8);
    list.and_then(|list| list.iter().map(known).collect()).ok_or_else(|| Problem::bad("these are not the numbers of characters"))
}
